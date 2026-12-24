"""DragonBase multi-tenant platform identity and organization control plane.

This module is additive: the existing local admin-key Studio and project-level
Auth/API-key model continue to work. Platform JWTs grant access only to projects
that belong to an organization where the account has an eligible membership.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from psycopg import errors

from app import security

ACCESS_TTL = max(300, min(int(os.getenv("DRAGONBASE_PLATFORM_ACCESS_TTL", "900")), 3600))
REFRESH_TTL_DAYS = max(1, min(int(os.getenv("DRAGONBASE_PLATFORM_REFRESH_TTL_DAYS", "30")), 90))
SLUG_RE = re.compile(r"[^a-z0-9]+")
ALLOWED_ROLES = {"owner", "admin", "developer", "member", "billing", "reader"}
MANAGER_ROLES = {"owner", "admin"}
PROJECT_MANAGER_ROLES = {"owner", "admin", "developer"}


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RegisterInput(Model):
    email: EmailStr
    password: str = Field(min_length=12, max_length=256)
    display_name: str = Field(min_length=1, max_length=80)
    invite_token: str | None = Field(default=None, min_length=32, max_length=256)


class VerifyEmailInput(Model):
    token: str = Field(min_length=32, max_length=256)


class LoginInput(Model):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    mfa_code: str | None = Field(default=None, min_length=6, max_length=32)


class RefreshInput(Model):
    refresh_token: str = Field(min_length=20, max_length=300)


class PasswordResetRequest(Model):
    email: EmailStr


class PasswordResetComplete(Model):
    token: str = Field(min_length=32, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class OrganizationCreate(Model):
    name: str = Field(min_length=2, max_length=120)


class InviteCreate(Model):
    email: EmailStr
    role: Literal["admin", "developer", "member", "billing", "reader"] = "member"


class InviteAccept(Model):
    token: str = Field(min_length=32, max_length=256)


class MembershipUpdate(Model):
    role: Literal["admin", "developer", "member", "billing", "reader"]


class MfaConfirm(Model):
    secret: str = Field(pattern=r"^[A-Z2-7]{32}$")
    code: str = Field(pattern=r"^[0-9]{6}$")


class MfaDisable(Model):
    password: str = Field(min_length=1, max_length=256)
    code: str = Field(min_length=6, max_length=32)


class ProjectCreate(Model):
    name: str = Field(min_length=2, max_length=60)


def _jwt_secret() -> str:
    value = os.getenv("DRAGONBASE_JWT_SECRET", "")
    if len(value) < 32:
        raise HTTPException(503, "La autenticación de plataforma no está configurada correctamente.")
    return value


def _api_pepper() -> str:
    value = os.getenv("DRAGONBASE_API_KEY_PEPPER", "")
    if len(value) < 32:
        raise HTTPException(503, "La autenticación de plataforma no está configurada correctamente.")
    return value


def _slug(value: str) -> str:
    slug = SLUG_RE.sub("-", value.strip().lower()).strip("-")[:54].strip("-")
    return slug or "organizacion"


def _request_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _rate_limit(core: Any, scope: str, request: Request, identifier: str, *, limit: int, window_seconds: int) -> None:
    """Database-backed fixed-window rate limit shared by all API workers."""
    now = int(time.time())
    window_start = now - (now % window_seconds)
    raw = f"{scope}|{_request_ip(request)}|{identifier.lower()}|{window_start}"
    bucket = security.digest_secret(raw, _api_pepper())
    with core._connect() as conn:
        row = conn.execute("""
            INSERT INTO control.rate_limit_buckets(bucket_key,hits,expires_at,updated_at)
            VALUES (%s,1,to_timestamp(%s),NOW())
            ON CONFLICT(bucket_key) DO UPDATE
              SET hits=control.rate_limit_buckets.hits+1,
                  expires_at=EXCLUDED.expires_at,
                  updated_at=NOW()
            RETURNING hits
        """, (bucket, window_start + window_seconds + 60)).fetchone()
        conn.execute("DELETE FROM control.rate_limit_buckets WHERE expires_at < NOW()")
    if row and row["hits"] > limit:
        retry = max(1, window_start + window_seconds - now)
        raise HTTPException(429, "Demasiadas solicitudes. Intenta de nuevo más tarde.", headers={"Retry-After": str(retry)})


def _token_digest(token: str) -> str:
    return security.digest_secret(token, _api_pepper())


def _send_platform_email(core: Any, address: str, subject: str, text: str) -> None:
    # Reuse the SMTP implementation already proven by the secure-report workflow.
    core._send_report_email(address, subject, text)


def _issue_platform_pair(core: Any, user: dict[str, Any]) -> dict[str, Any]:
    session_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    access = security.issue_token(
        {"sub": str(user["id"]), "sid": str(session_id), "token_type": "platform"},
        _jwt_secret(), ACCESS_TTL,
    )
    refresh = security.new_refresh_token()
    with core._connect() as conn:
        conn.execute("""
            INSERT INTO control.platform_sessions(id,user_id,refresh_hash,expires_at)
            VALUES (%s,%s,%s,%s)
        """, (session_id, user["id"], _token_digest(refresh), now + timedelta(days=REFRESH_TTL_DAYS)))
    return {
        "access_token": access, "token_type": "bearer", "expires_in": ACCESS_TTL,
        "refresh_token": refresh,
        "user": {"id": str(user["id"]), "email": user["email"], "display_name": user["display_name"]},
    }


def platform_context(core: Any, authorization: str | None) -> dict[str, Any]:
    if not authorization:
        raise HTTPException(401, "Se requiere una sesión de DragonBase Platform.")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "Authorization debe usar Bearer.")
    try:
        claims = security.verify_token(token, _jwt_secret())
        if claims.get("token_type") != "platform":
            raise ValueError("token type")
        user_id, session_id = uuid.UUID(claims["sub"]), uuid.UUID(claims["sid"])
    except (ValueError, KeyError, TypeError):
        raise HTTPException(401, "Sesión de plataforma no válida o vencida.")
    with core._connect() as conn:
        row = conn.execute("""
            SELECT u.id,u.email,u.display_name,u.email_verified_at,u.disabled,s.id AS session_id
            FROM control.platform_users u
            JOIN control.platform_sessions s ON s.user_id=u.id
            WHERE u.id=%s AND s.id=%s AND u.disabled=FALSE
              AND u.email_verified_at IS NOT NULL
              AND s.revoked_at IS NULL AND s.expires_at>NOW()
        """, (user_id, session_id)).fetchone()
    if not row:
        raise HTTPException(401, "La cuenta está deshabilitada o la sesión fue revocada.")
    return {"id": str(row["id"]), "email": row["email"], "display_name": row["display_name"], "session_id": str(row["session_id"])}


def authorize_project_admin(core: Any, project_id: str, authorization: str | None) -> dict[str, Any]:
    """Authorize a platform owner/admin/developer only for an organization project."""
    user = platform_context(core, authorization)
    try:
        parsed_project = uuid.UUID(project_id)
        parsed_user = uuid.UUID(user["id"])
    except ValueError:
        raise HTTPException(404, "Proyecto no disponible para esta cuenta.")
    with core._connect() as conn:
        row = conn.execute("""
            SELECT p.id,p.organization_id,m.role,o.status AS organization_status
            FROM control.projects p
            JOIN control.organizations o ON o.id=p.organization_id
            JOIN control.organization_memberships m ON m.organization_id=o.id
            WHERE p.id=%s AND m.user_id=%s
        """, (parsed_project, parsed_user)).fetchone()
    if not row or row["organization_status"] != "active":
        raise HTTPException(404, "Proyecto no disponible para esta cuenta.")
    if row["role"] not in PROJECT_MANAGER_ROLES:
        raise HTTPException(403, "Tu rol no permite administrar este proyecto.")
    return user


def _organization_role(core: Any, organization_id: str, user: dict[str, Any], allowed: set[str] | None = None) -> str:
    try:
        org_id = uuid.UUID(organization_id)
    except ValueError:
        raise HTTPException(404, "Organización no encontrada.")
    with core._connect() as conn:
        row = conn.execute("""
            SELECT m.role,o.status FROM control.organization_memberships m
            JOIN control.organizations o ON o.id=m.organization_id
            WHERE m.organization_id=%s AND m.user_id=%s
        """, (org_id, uuid.UUID(user["id"]))).fetchone()
    if not row or row["status"] != "active":
        raise HTTPException(404, "Organización no disponible para esta cuenta.")
    if allowed and row["role"] not in allowed:
        raise HTTPException(403, "Tu rol no permite realizar esta operación en la organización.")
    return row["role"]


def _mfa_key() -> bytes:
    return hashlib.sha256((_jwt_secret() + ":dragonbase-platform-mfa").encode()).digest()


def _encrypt_mfa_secret(secret: str) -> bytes:
    nonce = secrets.token_bytes(12)
    return nonce + AESGCM(_mfa_key()).encrypt(nonce, secret.encode("ascii"), b"dragonbase-platform-mfa")


def _decrypt_mfa_secret(value: bytes) -> str:
    raw = bytes(value)
    return AESGCM(_mfa_key()).decrypt(raw[:12], raw[12:], b"dragonbase-platform-mfa").decode("ascii")


def encrypt_webhook_secret(secret: str) -> bytes:
    nonce = secrets.token_bytes(12)
    return nonce + AESGCM(_mfa_key()).encrypt(nonce, secret.encode("utf-8"), b"dragonbase-webhook-secret")


def decrypt_webhook_secret(value: bytes) -> str:
    raw = bytes(value)
    return AESGCM(_mfa_key()).decrypt(raw[:12], raw[12:], b"dragonbase-webhook-secret").decode("utf-8")


def _totp(secret: str, at: int | None = None) -> str:
    counter = int((at if at is not None else time.time()) // 30)
    key = base64.b32decode(secret.upper() + "=" * ((8 - len(secret) % 8) % 8))
    message = counter.to_bytes(8, "big")
    digest = hmac.new(key, message, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    binary = int.from_bytes(digest[offset:offset + 4], "big") & 0x7FFFFFFF
    return f"{binary % 1_000_000:06d}"


def _verify_totp(secret: str, code: str) -> bool:
    now = int(time.time())
    return any(hmac.compare_digest(_totp(secret, now + offset * 30), code) for offset in (-1, 0, 1))


def _verify_mfa(core: Any, user: dict[str, Any], code: str | None) -> bool:
    if not user.get("mfa_secret_enc"):
        return True
    if not code:
        return False
    try:
        secret = _decrypt_mfa_secret(user["mfa_secret_enc"])
        if _verify_totp(secret, code):
            return True
    except Exception:
        return False
    digest = _token_digest(code)
    with core._connect() as conn:
        updated = conn.execute("""
            UPDATE control.platform_users
            SET mfa_recovery_hashes=array_remove(mfa_recovery_hashes,%s),updated_at=NOW()
            WHERE id=%s AND %s=ANY(mfa_recovery_hashes)
            RETURNING id
        """, (digest, user["id"], digest)).fetchone()
    return bool(updated)


def _platform_audit(core: Any, actor_email: str, action: str, organization_id: str | None = None, details: dict[str, Any] | None = None) -> None:
    resource_id = organization_id or "platform"
    with core._connect() as conn:
        conn.execute("""
            INSERT INTO control.audit_logs(project_id,actor_type,actor_id,action,resource_type,resource_id,metadata)
            VALUES (NULL,'user',%s,%s,%s,%s,%s)
        """, (actor_email[:180], action[:80], "organization" if organization_id else "platform", resource_id[:180], __import__("psycopg.types.json", fromlist=["Jsonb"]).Jsonb(details or {})))


def _new_email_token(core: Any, user_id: uuid.UUID, purpose: str, ttl: timedelta) -> str:
    raw = secrets.token_urlsafe(36)
    with core._connect() as conn:
        conn.execute("""
            UPDATE control.platform_email_tokens SET consumed_at=NOW()
            WHERE user_id=%s AND purpose=%s AND consumed_at IS NULL
        """, (user_id, purpose))
        conn.execute("""
            INSERT INTO control.platform_email_tokens(id,user_id,purpose,token_hash,expires_at)
            VALUES (%s,%s,%s,%s,%s)
        """, (uuid.uuid4(), user_id, purpose, _token_digest(raw), datetime.now(timezone.utc) + ttl))
    return raw


def build_router(core: Any) -> APIRouter:
    router = APIRouter()

    def require_user(authorization: str | None) -> dict[str, Any]:
        return platform_context(core, authorization)

    @router.post("/api/v1/platform/auth/register", status_code=202)
    def platform_register(payload: RegisterInput, request: Request):
        _rate_limit(core, "platform-register", request, str(payload.email), limit=5, window_seconds=3600)
        email = str(payload.email).strip().lower()
        display_name = payload.display_name.strip()
        if not display_name:
            raise HTTPException(422, "El nombre visible es obligatorio.")
        if payload.invite_token:
            with core._connect() as conn:
                pending_invite = conn.execute("""
                    SELECT email FROM control.organization_invites
                    WHERE token_hash=%s AND accepted_at IS NULL AND revoked_at IS NULL AND expires_at>NOW()
                """, (_token_digest(payload.invite_token),)).fetchone()
            if not pending_invite or pending_invite["email"].lower() != email:
                raise HTTPException(400, "La invitación no corresponde a ese correo o ya venció.")
        try:
            password_hash = security.hash_password(payload.password)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        user_id = uuid.uuid4()
        try:
            with core._connect() as conn:
                conn.execute("""
                    INSERT INTO control.platform_users(id,email,display_name,password_hash)
                    VALUES (%s,%s,%s,%s)
                """, (user_id, email, display_name, password_hash))
        except errors.UniqueViolation:
            raise HTTPException(409, "Ya existe una cuenta con ese correo.")
        raw = _new_email_token(core, user_id, "verify_email", timedelta(minutes=30))
        verify_url = f"{core.REPORT_PUBLIC_URL}/platform#verify={raw}"
        if payload.invite_token:
            verify_url += f"&invite={payload.invite_token}"
        try:
            _send_platform_email(core, email, "Verifica tu cuenta de DragonBase", f"Hola {display_name},\n\nConfirma tu correo para activar tu cuenta de DragonBase:\n{verify_url}\n\nEl enlace vence en 30 minutos. Si no solicitaste esta cuenta, ignora este mensaje.")
        except HTTPException:
            # Account remains pending and can request a fresh verification link.
            raise
        return {"accepted": True, "email_verification_required": True, "message": "Revisa tu correo para verificar la cuenta."}

    @router.post("/api/v1/platform/auth/resend-verification", status_code=202)
    def resend_verification(payload: PasswordResetRequest, request: Request):
        _rate_limit(core, "platform-resend-verification", request, str(payload.email), limit=3, window_seconds=3600)
        email = str(payload.email).strip().lower()
        with core._connect() as conn:
            user = conn.execute("SELECT id,email,display_name,email_verified_at,disabled FROM control.platform_users WHERE email=%s", (email,)).fetchone()
        if user and not user["email_verified_at"] and not user["disabled"]:
            raw = _new_email_token(core, user["id"], "verify_email", timedelta(minutes=30))
            url = f"{core.REPORT_PUBLIC_URL}/platform#verify={raw}"
            _send_platform_email(core, email, "Verifica tu cuenta de DragonBase", f"Hola {user['display_name']},\n\nVerifica tu correo:\n{url}\n\nVence en 30 minutos.")
        return {"accepted": True, "message": "Si existe una cuenta pendiente, enviaremos un enlace de verificación."}

    @router.post("/api/v1/platform/auth/verify-email")
    def verify_email(payload: VerifyEmailInput):
        digest = _token_digest(payload.token)
        with core._connect() as conn:
            row = conn.execute("""
                UPDATE control.platform_email_tokens SET consumed_at=NOW()
                WHERE token_hash=%s AND purpose='verify_email' AND consumed_at IS NULL AND expires_at>NOW()
                RETURNING user_id
            """, (digest,)).fetchone()
            if not row:
                raise HTTPException(400, "El enlace de verificación no es válido o ya venció.")
            user = conn.execute("""
                UPDATE control.platform_users SET email_verified_at=COALESCE(email_verified_at,NOW()),updated_at=NOW()
                WHERE id=%s AND disabled=FALSE
                RETURNING id,email,display_name
            """, (row["user_id"],)).fetchone()
        if not user:
            raise HTTPException(400, "La cuenta no está disponible.")
        return {"verified": True, **_issue_platform_pair(core, user)}

    @router.post("/api/v1/platform/auth/login")
    def platform_login(payload: LoginInput, request: Request):
        email = str(payload.email).strip().lower()
        _rate_limit(core, "platform-login", request, email, limit=10, window_seconds=900)
        with core._connect() as conn:
            user = conn.execute("""
                SELECT id,email,display_name,password_hash,email_verified_at,disabled,mfa_secret_enc
                FROM control.platform_users WHERE email=%s
            """, (email,)).fetchone()
        if not user or user["disabled"] or not security.verify_password(payload.password, user["password_hash"]):
            raise HTTPException(401, "Correo o contraseña incorrectos.")
        if not user["email_verified_at"]:
            raise HTTPException(403, "Verifica tu correo antes de iniciar sesión.")
        if not _verify_mfa(core, user, payload.mfa_code):
            raise HTTPException(401, "Se requiere un código MFA válido.")
        with core._connect() as conn:
            conn.execute("DELETE FROM control.platform_sessions WHERE user_id=%s AND expires_at<NOW()", (user["id"],))
        return _issue_platform_pair(core, user)

    @router.post("/api/v1/platform/auth/refresh")
    def platform_refresh(payload: RefreshInput):
        digest = _token_digest(payload.refresh_token)
        with core._connect() as conn:
            user = conn.execute("""
                WITH consumed AS (
                    UPDATE control.platform_sessions SET revoked_at=NOW()
                    WHERE refresh_hash=%s AND revoked_at IS NULL AND expires_at>NOW()
                    RETURNING user_id
                )
                SELECT u.id,u.email,u.display_name,u.disabled,u.email_verified_at
                FROM consumed c JOIN control.platform_users u ON u.id=c.user_id
                WHERE u.disabled=FALSE AND u.email_verified_at IS NOT NULL
            """, (digest,)).fetchone()
        if not user:
            raise HTTPException(401, "La sesión de renovación no es válida o ya fue utilizada.")
        return _issue_platform_pair(core, user)

    @router.post("/api/v1/platform/auth/logout")
    def platform_logout(payload: RefreshInput):
        with core._connect() as conn:
            conn.execute("UPDATE control.platform_sessions SET revoked_at=NOW() WHERE refresh_hash=%s AND revoked_at IS NULL", (_token_digest(payload.refresh_token),))
        return {"logged_out": True}

    @router.get("/api/v1/platform/auth/me")
    def platform_me(authorization: str | None = Header(default=None, alias="Authorization")):
        user = require_user(authorization)
        with core._connect() as conn:
            orgs = conn.execute("""
                SELECT o.id,o.name,o.slug,m.role,o.status
                FROM control.organization_memberships m
                JOIN control.organizations o ON o.id=m.organization_id
                WHERE m.user_id=%s ORDER BY o.created_at
            """, (uuid.UUID(user["id"]),)).fetchall()
        return {"user": user, "organizations": orgs}

    @router.post("/api/v1/platform/auth/password-reset/request", status_code=202)
    def password_reset_request(payload: PasswordResetRequest, request: Request):
        email = str(payload.email).strip().lower()
        _rate_limit(core, "platform-password-reset", request, email, limit=3, window_seconds=3600)
        with core._connect() as conn:
            user = conn.execute("SELECT id,email,display_name,email_verified_at,disabled FROM control.platform_users WHERE email=%s", (email,)).fetchone()
        if user and user["email_verified_at"] and not user["disabled"]:
            raw = _new_email_token(core, user["id"], "password_reset", timedelta(minutes=30))
            url = f"{core.REPORT_PUBLIC_URL}/platform#reset={raw}"
            _send_platform_email(core, email, "Recuperación de contraseña DragonBase", f"Hola {user['display_name']},\n\nSolicitaste restablecer tu contraseña:\n{url}\n\nEl enlace vence en 30 minutos. Si no lo solicitaste, ignora este mensaje.")
        return {"accepted": True, "message": "Si la cuenta existe y está verificada, recibirás instrucciones por correo."}

    @router.post("/api/v1/platform/auth/password-reset/complete")
    def password_reset_complete(payload: PasswordResetComplete):
        try:
            encoded = security.hash_password(payload.new_password)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        with core._connect() as conn:
            token = conn.execute("""
                UPDATE control.platform_email_tokens SET consumed_at=NOW()
                WHERE token_hash=%s AND purpose='password_reset' AND consumed_at IS NULL AND expires_at>NOW()
                RETURNING user_id
            """, (_token_digest(payload.token),)).fetchone()
            if not token:
                raise HTTPException(400, "El enlace de recuperación no es válido o ya venció.")
            conn.execute("UPDATE control.platform_users SET password_hash=%s,updated_at=NOW() WHERE id=%s", (encoded, token["user_id"]))
            conn.execute("UPDATE control.platform_sessions SET revoked_at=NOW() WHERE user_id=%s AND revoked_at IS NULL", (token["user_id"],))
            actor = conn.execute("SELECT email FROM control.platform_users WHERE id=%s", (token["user_id"],)).fetchone()
        _platform_audit(core, actor["email"] if actor else "platform", "platform.password_reset.completed")
        return {"password_reset": True, "message": "Contraseña actualizada. Inicia sesión nuevamente."}

    @router.post("/api/v1/platform/auth/mfa/start")
    def mfa_start(authorization: str | None = Header(default=None, alias="Authorization")):
        user = require_user(authorization)
        with core._connect() as conn:
            row = conn.execute("SELECT mfa_secret_enc FROM control.platform_users WHERE id=%s", (uuid.UUID(user["id"]),)).fetchone()
        if row and row["mfa_secret_enc"]:
            raise HTTPException(409, "MFA ya está activado.")
        secret = base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")
        issuer = "DragonBase"
        label = f"{issuer}:{user['email']}"
        uri = f"otpauth://totp/{label}?secret={secret}&issuer={issuer}&algorithm=SHA1&digits=6&period=30"
        return {"secret": secret, "otpauth_uri": uri, "message": "Guarda el secreto temporal y confirma con el código de tu aplicación autenticadora."}

    @router.post("/api/v1/platform/auth/mfa/confirm")
    def mfa_confirm(payload: MfaConfirm, authorization: str | None = Header(default=None, alias="Authorization")):
        user = require_user(authorization)
        if not _verify_totp(payload.secret, payload.code):
            raise HTTPException(422, "El código TOTP no coincide. Comprueba la hora del autenticador.")
        recovery = [secrets.token_urlsafe(9) for _ in range(8)]
        hashed = [_token_digest(code) for code in recovery]
        with core._connect() as conn:
            stored = conn.execute("""
                UPDATE control.platform_users SET mfa_secret_enc=%s,mfa_recovery_hashes=%s,updated_at=NOW()
                WHERE id=%s AND mfa_secret_enc IS NULL RETURNING id
            """, (_encrypt_mfa_secret(payload.secret), hashed, uuid.UUID(user["id"]))).fetchone()
        if not stored:
            raise HTTPException(409, "MFA ya fue activado en otra solicitud.")
        _platform_audit(core, user["email"], "platform.mfa.enabled", details={"method": "totp"})
        return {"mfa_enabled": True, "recovery_codes": recovery, "warning": "Guarda estos códigos fuera de DragonBase; solo se muestran una vez."}

    @router.post("/api/v1/platform/auth/mfa/disable")
    def mfa_disable(payload: MfaDisable, authorization: str | None = Header(default=None, alias="Authorization")):
        user = require_user(authorization)
        with core._connect() as conn:
            row = conn.execute("SELECT id,password_hash,mfa_secret_enc FROM control.platform_users WHERE id=%s", (uuid.UUID(user["id"]),)).fetchone()
        if not row or not row["mfa_secret_enc"]:
            raise HTTPException(409, "MFA no está activado.")
        if not security.verify_password(payload.password, row["password_hash"]) or not _verify_mfa(core, row, payload.code):
            raise HTTPException(401, "Contraseña o código MFA incorrectos.")
        with core._connect() as conn:
            conn.execute("UPDATE control.platform_users SET mfa_secret_enc=NULL,mfa_recovery_hashes=ARRAY[]::TEXT[],updated_at=NOW() WHERE id=%s", (row["id"],))
        _platform_audit(core, user["email"], "platform.mfa.disabled")
        return {"mfa_enabled": False}

    @router.get("/api/v1/platform/organizations")
    def list_organizations(authorization: str | None = Header(default=None, alias="Authorization")):
        user = require_user(authorization)
        with core._connect() as conn:
            rows = conn.execute("""
                SELECT o.id,o.name,o.slug,o.status,m.role,o.created_at
                FROM control.organization_memberships m JOIN control.organizations o ON o.id=m.organization_id
                WHERE m.user_id=%s ORDER BY o.created_at
            """, (uuid.UUID(user["id"]),)).fetchall()
        return {"items": rows}

    @router.post("/api/v1/platform/organizations", status_code=201)
    def create_organization(payload: OrganizationCreate, authorization: str | None = Header(default=None, alias="Authorization")):
        user = require_user(authorization)
        name = payload.name.strip()
        if len(name) < 2:
            raise HTTPException(422, "El nombre de la organización debe contener al menos dos caracteres.")
        org_id = uuid.uuid4()
        base_slug = _slug(name)
        slug = f"{base_slug[:45]}-{org_id.hex[:8]}"
        with core._connect() as conn:
            conn.execute("INSERT INTO control.organizations(id,name,slug,owner_user_id) VALUES (%s,%s,%s,%s)", (org_id, name, slug, uuid.UUID(user["id"])))
            conn.execute("INSERT INTO control.organization_memberships(id,organization_id,user_id,role) VALUES (%s,%s,%s,'owner')", (uuid.uuid4(), org_id, uuid.UUID(user["id"])))
        _platform_audit(core, user["email"], "organization.created", str(org_id), {"slug": slug})
        return {"id": str(org_id), "name": name, "slug": slug, "role": "owner"}

    @router.get("/api/v1/platform/organizations/{organization_id}/members")
    def list_members(organization_id: str, authorization: str | None = Header(default=None, alias="Authorization")):
        user = require_user(authorization)
        _organization_role(core, organization_id, user)
        with core._connect() as conn:
            rows = conn.execute("""
                SELECT u.id,u.email,u.display_name,m.role,m.joined_at
                FROM control.organization_memberships m JOIN control.platform_users u ON u.id=m.user_id
                WHERE m.organization_id=%s ORDER BY m.joined_at
            """, (uuid.UUID(organization_id),)).fetchall()
        return {"items": rows}

    @router.post("/api/v1/platform/organizations/{organization_id}/invites", status_code=201)
    def create_invite(organization_id: str, payload: InviteCreate, request: Request,
                      authorization: str | None = Header(default=None, alias="Authorization")):
        user = require_user(authorization)
        actor_role = _organization_role(core, organization_id, user, MANAGER_ROLES)
        if actor_role == "admin" and payload.role == "admin":
            raise HTTPException(403, "Solo un propietario puede invitar a otro administrador.")
        email = str(payload.email).strip().lower()
        _rate_limit(core, "organization-invite", request, f"{organization_id}:{email}", limit=20, window_seconds=3600)
        raw = secrets.token_urlsafe(36)
        invite_id = uuid.uuid4()
        with core._connect() as conn:
            conn.execute("""
                INSERT INTO control.organization_invites(id,organization_id,email,role,token_hash,invited_by,expires_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s)
            """, (invite_id, uuid.UUID(organization_id), email, payload.role, _token_digest(raw), uuid.UUID(user["id"]), datetime.now(timezone.utc) + timedelta(days=7)))
            org = conn.execute("SELECT name FROM control.organizations WHERE id=%s", (uuid.UUID(organization_id),)).fetchone()
        url = f"{core.REPORT_PUBLIC_URL}/platform#invite={raw}"
        try:
            _send_platform_email(core, email, f"Invitación a {org['name']} en DragonBase", f"Has sido invitado a la organización {org['name']} con el rol {payload.role}.\n\nInicia sesión o crea una cuenta verificada y acepta la invitación aquí:\n{url}\n\nLa invitación vence en 7 días.")
        except HTTPException:
            with core._connect() as conn:
                conn.execute("UPDATE control.organization_invites SET revoked_at=NOW() WHERE id=%s", (invite_id,))
            raise
        _platform_audit(core, user["email"], "organization.invite.created", organization_id, {"invite_id": str(invite_id), "email": email, "role": payload.role})
        return {"id": str(invite_id), "email": email, "role": payload.role, "expires_in_days": 7, "sent": True}

    @router.post("/api/v1/platform/organization-invites/accept")
    def accept_invite(payload: InviteAccept, authorization: str | None = Header(default=None, alias="Authorization")):
        user = require_user(authorization)
        digest = _token_digest(payload.token)
        with core._connect() as conn:
            invite = conn.execute("""
                UPDATE control.organization_invites SET accepted_at=NOW()
                WHERE token_hash=%s AND accepted_at IS NULL AND revoked_at IS NULL AND expires_at>NOW()
                RETURNING id,organization_id,email,role
            """, (digest,)).fetchone()
            if not invite:
                raise HTTPException(400, "La invitación no es válida, fue revocada o venció.")
            if invite["email"].lower() != user["email"].lower():
                # Restore acceptance state to avoid consuming an invite with the wrong account.
                conn.execute("UPDATE control.organization_invites SET accepted_at=NULL WHERE id=%s", (invite["id"],))
                raise HTTPException(403, "La invitación fue enviada a otro correo.")
            conn.execute("""
                INSERT INTO control.organization_memberships(id,organization_id,user_id,role,invited_by)
                SELECT %s,%s,%s,%s,invited_by FROM control.organization_invites WHERE id=%s
                ON CONFLICT(organization_id,user_id) DO NOTHING
            """, (uuid.uuid4(), invite["organization_id"], uuid.UUID(user["id"]), invite["role"], invite["id"]))
            effective_membership = conn.execute("""
                SELECT role FROM control.organization_memberships WHERE organization_id=%s AND user_id=%s
            """, (invite["organization_id"], uuid.UUID(user["id"]))).fetchone()
        _platform_audit(core, user["email"], "organization.invite.accepted", str(invite["organization_id"]), {"role": invite["role"]})
        return {"accepted": True, "organization_id": str(invite["organization_id"]), "role": effective_membership["role"]}

    @router.patch("/api/v1/platform/organizations/{organization_id}/members/{member_id}")
    def update_member(organization_id: str, member_id: str, payload: MembershipUpdate,
                      authorization: str | None = Header(default=None, alias="Authorization")):
        user = require_user(authorization)
        actor_role = _organization_role(core, organization_id, user, MANAGER_ROLES)
        try:
            target_id = uuid.UUID(member_id)
        except ValueError:
            raise HTTPException(404, "Miembro no encontrado.")
        if payload.role == "admin" and actor_role != "owner":
            raise HTTPException(403, "Solo el propietario puede asignar el rol admin.")
        with core._connect() as conn:
            target = conn.execute("SELECT role FROM control.organization_memberships WHERE organization_id=%s AND user_id=%s", (uuid.UUID(organization_id), target_id)).fetchone()
            if not target:
                raise HTTPException(404, "Miembro no encontrado.")
            if target["role"] == "owner":
                raise HTTPException(409, "El propietario no puede ser degradado; transfiere la propiedad mediante el procedimiento de transferencia.")
            if actor_role == "admin" and target["role"] == "admin":
                raise HTTPException(403, "Solo el propietario puede modificar a otro administrador.")
            row = conn.execute("UPDATE control.organization_memberships SET role=%s WHERE organization_id=%s AND user_id=%s RETURNING role", (payload.role, uuid.UUID(organization_id), target_id)).fetchone()
        _platform_audit(core, user["email"], "organization.member.role_updated", organization_id, {"user_id": member_id, "role": row["role"]})
        return {"updated": True, "user_id": member_id, "role": row["role"]}

    @router.delete("/api/v1/platform/organizations/{organization_id}/members/{member_id}")
    def remove_member(organization_id: str, member_id: str,
                      authorization: str | None = Header(default=None, alias="Authorization")):
        user = require_user(authorization)
        _organization_role(core, organization_id, user, MANAGER_ROLES)
        try:
            target_id = uuid.UUID(member_id)
        except ValueError:
            raise HTTPException(404, "Miembro no encontrado.")
        if target_id == uuid.UUID(user["id"]):
            raise HTTPException(409, "No puedes eliminarte a ti mismo desde esta operación.")
        with core._connect() as conn:
            target = conn.execute("SELECT role FROM control.organization_memberships WHERE organization_id=%s AND user_id=%s", (uuid.UUID(organization_id), target_id)).fetchone()
            if not target:
                raise HTTPException(404, "Miembro no encontrado.")
            if target["role"] == "owner":
                raise HTTPException(409, "No se puede eliminar al propietario de la organización.")
            actor_role = _organization_role(core, organization_id, user)
            if actor_role == "admin" and target["role"] == "admin":
                raise HTTPException(403, "Solo el propietario puede eliminar a otro administrador.")
            conn.execute("DELETE FROM control.organization_memberships WHERE organization_id=%s AND user_id=%s", (uuid.UUID(organization_id), target_id))
        _platform_audit(core, user["email"], "organization.member.removed", organization_id, {"user_id": member_id})
        return {"removed": True, "user_id": member_id}

    @router.get("/api/v1/platform/organizations/{organization_id}/projects")
    def organization_projects(organization_id: str, authorization: str | None = Header(default=None, alias="Authorization")):
        user = require_user(authorization)
        _organization_role(core, organization_id, user)
        with core._connect() as conn:
            rows = conn.execute("""
                SELECT p.id,p.name,p.slug,p.database_name,p.organization_id,p.created_at,m.role AS organization_role
                FROM control.projects p
                JOIN control.organization_memberships m ON m.organization_id=p.organization_id
                WHERE p.organization_id=%s AND m.user_id=%s ORDER BY p.created_at DESC
            """, (uuid.UUID(organization_id), uuid.UUID(user["id"]))).fetchall()
        return {"items": rows}

    @router.post("/api/v1/platform/organizations/{organization_id}/projects", status_code=201)
    def create_organization_project(organization_id: str, payload: ProjectCreate,
                                    authorization: str | None = Header(default=None, alias="Authorization")):
        user = require_user(authorization)
        _organization_role(core, organization_id, user, PROJECT_MANAGER_ROLES)
        return core._provision_project_resource(payload.name, organization_id=organization_id)

    @router.get("/api/v1/platform/projects")
    def all_user_projects(authorization: str | None = Header(default=None, alias="Authorization")):
        user = require_user(authorization)
        with core._connect() as conn:
            rows = conn.execute("""
                SELECT p.id,p.name,p.slug,p.database_name,p.organization_id,p.created_at,
                       o.name AS organization_name,m.role AS organization_role
                FROM control.projects p
                JOIN control.organization_memberships m ON m.organization_id=p.organization_id
                JOIN control.organizations o ON o.id=p.organization_id
                WHERE m.user_id=%s AND o.status='active'
                ORDER BY p.created_at DESC
            """, (uuid.UUID(user["id"]),)).fetchall()
        return {"items": rows}

    @router.post("/api/v1/platform/projects/{project_id}/realtime/ticket")
    def platform_realtime_ticket(project_id: str, authorization: str | None = Header(default=None, alias="Authorization")):
        user = require_user(authorization)
        authorize_project_admin(core, project_id, authorization)
        ticket_id = uuid.uuid4()
        expires = datetime.now(timezone.utc) + timedelta(seconds=60)
        with core._connect() as conn:
            conn.execute("""
                INSERT INTO control.realtime_tickets(jti,project_id,expires_at,platform_user_id,platform_session_id)
                VALUES (%s,%s,%s,%s,%s)
            """, (ticket_id, uuid.UUID(project_id), expires, uuid.UUID(user["id"]), uuid.UUID(user["session_id"])))
        ticket = security.issue_token({
            "jti": str(ticket_id), "project_id": project_id, "token_type": "platform_realtime",
            "sub": user["id"], "sid": user["session_id"],
        }, _jwt_secret(), 60)
        return {"ticket": ticket, "expires_in": 60, "websocket": f"/api/v1/public/{project_id}/realtime"}

    @router.get("/api/v1/platform/engine")
    def platform_engine(authorization: str | None = Header(default=None, alias="Authorization")):
        user = require_user(authorization)
        with core._connect() as conn:
            row = conn.execute("SELECT current_setting('server_version') AS postgres_version,current_database() AS control_database").fetchone()
            count = conn.execute("""
                SELECT COUNT(*) AS count FROM control.projects p
                JOIN control.organization_memberships m ON m.organization_id=p.organization_id
                WHERE m.user_id=%s
            """, (uuid.UUID(user["id"]),)).fetchone()["count"]
        return {"engine": "PostgreSQL", "status": "online", "database_count": count, **row}

    return router


def platform_html_file(core: Any) -> HTMLResponse:
    path = core.APP_ROOT / "frontend" / "platform.html"
    if not path.is_file():
        raise HTTPException(404, "No se encontró el portal multiusuario.")
    return HTMLResponse(path.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})

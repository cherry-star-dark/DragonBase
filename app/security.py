"""Small, dependency-free security primitives for DragonBase local deployments.

Passwords are stored as PBKDF2-SHA256 hashes. Access tokens are short-lived HMAC
JWTs. API keys and refresh tokens are stored only as keyed SHA-256 digests.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any

PBKDF2_ITERATIONS = 480_000


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("La contraseña debe tener al menos 12 caracteres.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, rounds, salt_text, digest_text = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), _unb64(salt_text), int(rounds))
        return hmac.compare_digest(digest, _unb64(digest_text))
    except (ValueError, TypeError):
        return False


def digest_secret(value: str, pepper: str) -> str:
    return hashlib.sha256((pepper + value).encode("utf-8")).hexdigest()


def new_api_key(kind: str) -> str:
    prefix = "dbp_live_" if kind == "public" else "dbs_live_"
    return prefix + secrets.token_urlsafe(36)


def new_refresh_token() -> str:
    return "dbr_" + secrets.token_urlsafe(48)


def issue_token(claims: dict[str, Any], secret: str, ttl_seconds: int) -> str:
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {**claims, "iat": now, "exp": now + ttl_seconds, "iss": "dragonbase"}
    head = _b64(json.dumps(header, separators=(",", ":")).encode())
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    signing_input = f"{head}.{body}".encode()
    signature = hmac.new(secret.encode(), signing_input, hashlib.sha256).digest()
    return f"{head}.{body}.{_b64(signature)}"


def verify_token(token: str, secret: str, *, audience_project: str | None = None) -> dict[str, Any]:
    try:
        head, body, signature = token.split(".", 2)
        signing_input = f"{head}.{body}".encode()
        expected = hmac.new(secret.encode(), signing_input, hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _unb64(signature)):
            raise ValueError("firma")
        header = json.loads(_unb64(head))
        claims = json.loads(_unb64(body))
        if header.get("alg") != "HS256" or claims.get("iss") != "dragonbase":
            raise ValueError("cabecera")
        if int(claims.get("exp", 0)) <= int(time.time()):
            raise ValueError("expirado")
        if audience_project and claims.get("project_id") != audience_project:
            raise ValueError("proyecto")
        return claims
    except Exception as exc:
        raise ValueError("Token no válido o vencido.") from exc


def derive_runtime_password(secret: str, project_id: str) -> tuple[str, str]:
    """Return a deterministic per-project role name and high-entropy password."""
    compact = project_id.replace("-", "")
    role = f"db_runtime_{compact[:16]}"
    password = _b64(hmac.new(secret.encode(), f"runtime:{project_id}".encode(), hashlib.sha256).digest())
    return role, password

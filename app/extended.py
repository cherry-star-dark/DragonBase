"""DragonBase v0.9 platform services.

Adds identity, project API keys, runtime roles, PostgreSQL RLS policy helpers,
JSONB document collections, private file storage, audit, migrations, metrics,
and WebSocket change feeds on top of the PostgreSQL SQL engine.
"""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import psycopg
from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from fastapi.encoders import jsonable_encoder

from app import security
from app.tenancy import _rate_limit


logger = logging.getLogger("dragonbase.extensions")

IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,62}$")
COLLECTION_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,62}$")
MAX_UPLOAD_BYTES = int(os.getenv("DRAGONBASE_MAX_UPLOAD_BYTES", str(25 * 1024 * 1024)))
ACCESS_TTL = int(os.getenv("DRAGONBASE_ACCESS_TTL_SECONDS", "900"))
REFRESH_TTL_DAYS = int(os.getenv("DRAGONBASE_REFRESH_TTL_DAYS", "30"))
ROLE_SECRET = os.getenv("DRAGONBASE_ROLE_SECRET", "")
JWT_SECRET = os.getenv("DRAGONBASE_JWT_SECRET", "")
API_PEPPER = os.getenv("DRAGONBASE_API_KEY_PEPPER", "")
STORAGE_ROOT = Path(os.getenv("DRAGONBASE_STORAGE_PATH", "/var/lib/dragonbase/storage"))
BACKUP_ROOT = Path(os.getenv("DRAGONBASE_BACKUP_PATH", "/var/lib/dragonbase/backups"))


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ApiKeyCreate(Model):
    label: str = Field(min_length=2, max_length=60)
    kind: str = Field(pattern="^(public|service)$")
    scopes: list[str] = Field(default_factory=list, max_length=20)


class AuthSignup(Model):
    email: EmailStr
    password: str = Field(min_length=12, max_length=256)
    display_name: str = Field(min_length=1, max_length=80)


class AuthLogin(Model):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class AuthUserUpdate(Model):
    app_role: str | None = Field(default=None, min_length=2, max_length=32)
    disabled: bool | None = None


class RefreshRequest(Model):
    refresh_token: str = Field(min_length=20, max_length=300)


class RlsPolicyCreate(Model):
    schema: str = "public"
    table: str = Field(min_length=1, max_length=63)
    name: str = Field(min_length=1, max_length=63)
    command: str = Field(default="ALL", pattern="^(SELECT|INSERT|UPDATE|DELETE|ALL)$")
    mode: str = Field(pattern="^(public_read|authenticated|owner|service_role|app_role)$")
    owner_column: str | None = None
    app_role: str | None = None


class BucketCreate(Model):
    name: str = Field(min_length=2, max_length=63)
    public: bool = False
    max_file_size: int = Field(default=MAX_UPLOAD_BYTES, ge=1024, le=250 * 1024 * 1024)
    allowed_mime_types: list[str] = Field(default_factory=list, max_length=50)


class DocumentWrite(Model):
    data: dict[str, Any]


class MigrationCreate(Model):
    version: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=2, max_length=120)
    sql: str = Field(min_length=1, max_length=200_000)


class WebhookCreate(Model):
    name: str = Field(min_length=2, max_length=80)
    url: str = Field(min_length=8, max_length=2048)
    event: str = Field(min_length=3, max_length=100)
    enabled: bool = True


class ScheduleCreate(Model):
    name: str = Field(min_length=2, max_length=80)
    event: str = Field(min_length=3, max_length=100, pattern=r"^[a-zA-Z0-9_.:-]+$")
    interval_seconds: int = Field(ge=60, le=31536000)
    payload: dict[str, Any] = Field(default_factory=dict)


def _need_secrets() -> None:
    if min(len(ROLE_SECRET), len(JWT_SECRET), len(API_PEPPER)) < 32:
        raise RuntimeError("Faltan secretos de v0.9. Ejecuta el inicializador para generar DRAGONBASE_ROLE_SECRET, DRAGONBASE_JWT_SECRET y DRAGONBASE_API_KEY_PEPPER.")


def _project_runtime_credentials(core: Any, project: dict[str, Any]) -> tuple[str, str]:
    return security.derive_runtime_password(ROLE_SECRET, str(project["id"]))


def _runtime_connect(core: Any, project: dict[str, Any]) -> psycopg.Connection:
    role, password = _project_runtime_credentials(core, project)
    opts = core.conninfo_to_dict(core.DATABASE_URL)
    opts.update({"dbname": project["database_name"], "user": role, "password": password})
    return psycopg.connect(**opts, row_factory=dict_row, connect_timeout=8)


def _grant_runtime_access(core: Any, project: dict[str, Any]) -> None:
    """Create a project runtime login and grant only project-scoped access.

    The provisioner owns the database and grants USAGE on the default public
    schema. The application role grants table/sequence privileges only on
    objects it created, avoiding a GRANT attempted by a non-owner.
    """
    role_name, password = _project_runtime_credentials(core, project)
    with core._provisioner_connect("postgres") as conn:
        existing = conn.execute("""
            SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolinherit, rolbypassrls
            FROM pg_roles WHERE rolname=%s
        """, (role_name,)).fetchone()
        if not existing:
            conn.execute(sql.SQL(
                "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS"
            ).format(sql.Identifier(role_name), sql.Literal(password)))
            # PostgreSQL 16+ automatically grants a CREATEROLE creator
            # ADMIN OPTION on the role it creates, with SET/INHERIT disabled.
            # Do not add a second membership with SET enabled: the provisioner
            # must administer/drop this role without being able to SET ROLE into it.
        elif (not existing["rolcanlogin"] or existing["rolsuper"] or existing["rolcreatedb"]
              or existing["rolcreaterole"] or existing["rolinherit"] or existing["rolbypassrls"]):
            raise RuntimeError(f"El rol runtime {role_name} existe con atributos inseguros; revísalo como postgres.")
        conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
            sql.Identifier(project["database_name"]), sql.Identifier(role_name)
        ))

    # The provisioner is the database owner. PostgreSQL 15+ makes public owned
    # by pg_database_owner, so this privileged connection grants schema USAGE.
    with core._provisioner_connect(project["database_name"]) as conn:
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(role_name)))

    admin_user = core.conninfo_to_dict(core.DATABASE_URL).get("user", "dragonbase_app")
    with core._connect(project["database_name"]) as conn:
        schemas = conn.execute("""
            SELECT schema_name FROM information_schema.schemata
            WHERE schema_name NOT LIKE 'pg_%'
              AND schema_name NOT IN ('information_schema', 'dragonbase_internal', 'public')
        """).fetchall()
        runtime = sql.Identifier(role_name)
        for row in schemas:
            ident = sql.Identifier(row["schema_name"])
            # Custom schemas are created/owned through the app connection.
            conn.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(ident, runtime))
            conn.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {} TO {}").format(ident, runtime))
            conn.execute(sql.SQL("GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA {} TO {}").format(ident, runtime))
            conn.execute(sql.SQL(
                "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA {} "
                "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {}"
            ).format(sql.Identifier(admin_user), ident, runtime))
            conn.execute(sql.SQL(
                "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA {} "
                "GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO {}"
            ).format(sql.Identifier(admin_user), ident, runtime))

        # Application-created public tables can be granted by their owner.
        conn.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}").format(runtime))
        conn.execute(sql.SQL("GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO {}").format(runtime))
        conn.execute(sql.SQL(
            "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public "
            "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {}"
        ).format(sql.Identifier(admin_user), runtime))
        conn.execute(sql.SQL(
            "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public "
            "GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO {}"
        ).format(sql.Identifier(admin_user), runtime))


def _install_realtime_trigger(core: Any, conn: psycopg.Connection, schema: str, table: str, project_id: str) -> None:
    if not IDENT.fullmatch(schema) or not IDENT.fullmatch(table):
        return
    conn.execute("CREATE SCHEMA IF NOT EXISTS dragonbase_internal")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS dragonbase_internal.realtime_events (
            id BIGSERIAL PRIMARY KEY,
            project_id UUID NOT NULL,
            schema_name TEXT NOT NULL,
            table_name TEXT NOT NULL,
            operation TEXT NOT NULL,
            row_id TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
    """)
    conn.execute("""
        CREATE OR REPLACE FUNCTION dragonbase_internal.capture_change()
        RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, dragonbase_internal AS $$
        DECLARE row_value JSONB; row_key TEXT; event_id BIGINT;
        BEGIN
          IF TG_OP = 'DELETE' THEN row_value := to_jsonb(OLD); ELSE row_value := to_jsonb(NEW); END IF;
          row_key := COALESCE(row_value->>'id', row_value->>'uuid', row_value->>'document_id');
          INSERT INTO dragonbase_internal.realtime_events(project_id, schema_name, table_name, operation, row_id)
          VALUES (TG_ARGV[0]::uuid, TG_TABLE_SCHEMA, TG_TABLE_NAME, TG_OP, row_key) RETURNING id INTO event_id;
          PERFORM pg_notify('dragonbase_events', json_build_object('id', event_id, 'schema', TG_TABLE_SCHEMA,
            'table', TG_TABLE_NAME, 'operation', TG_OP, 'row_id', row_key)::text);
          IF TG_OP = 'DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
        END; $$
    """)
    trigger_name = f"db_realtime_{hashlib.sha1((schema + '.' + table).encode()).hexdigest()[:18]}"
    found = conn.execute("SELECT 1 FROM pg_trigger WHERE tgname=%s AND NOT tgisinternal", (trigger_name,)).fetchone()
    if not found:
        conn.execute(sql.SQL("CREATE TRIGGER {} AFTER INSERT OR UPDATE OR DELETE ON {}.{} FOR EACH ROW EXECUTE FUNCTION dragonbase_internal.capture_change({})").format(
            sql.Identifier(trigger_name), sql.Identifier(schema), sql.Identifier(table), sql.Literal(project_id)))


def _ensure_project_surface(core: Any, project: dict[str, Any]) -> None:
    _grant_runtime_access(core, project)
    with core._project_db(project) as conn:
        conn.execute("CREATE SCHEMA IF NOT EXISTS dragonbase_internal")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS dragonbase_internal.realtime_events (
                id BIGSERIAL PRIMARY KEY, project_id UUID NOT NULL, schema_name TEXT NOT NULL,
                table_name TEXT NOT NULL, operation TEXT NOT NULL, row_id TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS public.dragonbase_documents (
                collection TEXT NOT NULL, document_id UUID NOT NULL, owner_id UUID NOT NULL,
                data JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                PRIMARY KEY(collection, document_id, owner_id)
            )
        """)
        conn.execute("ALTER TABLE public.dragonbase_documents ENABLE ROW LEVEL SECURITY")
        conn.execute("ALTER TABLE public.dragonbase_documents FORCE ROW LEVEL SECURITY")
        # Per-user policies, with a default-deny posture for anonymous traffic.
        for pname, cmd, clause in [
            ("db_docs_select_owner", "SELECT", "owner_id::text = NULLIF(current_setting('dragonbase.user_id', true), '') OR current_setting('dragonbase.api_role', true) = 'service_role'"),
            ("db_docs_insert_owner", "INSERT", "owner_id::text = NULLIF(current_setting('dragonbase.user_id', true), '') OR current_setting('dragonbase.api_role', true) = 'service_role'"),
            ("db_docs_update_owner", "UPDATE", "owner_id::text = NULLIF(current_setting('dragonbase.user_id', true), '') OR current_setting('dragonbase.api_role', true) = 'service_role'"),
            ("db_docs_delete_owner", "DELETE", "owner_id::text = NULLIF(current_setting('dragonbase.user_id', true), '') OR current_setting('dragonbase.api_role', true) = 'service_role'"),
        ]:
            conn.execute(sql.SQL("DROP POLICY IF EXISTS {} ON public.dragonbase_documents").format(sql.Identifier(pname)))
            if cmd == "SELECT":
                stmt = sql.SQL("CREATE POLICY {} ON public.dragonbase_documents FOR SELECT USING ({})").format(sql.Identifier(pname), sql.SQL(clause))
            elif cmd == "INSERT":
                stmt = sql.SQL("CREATE POLICY {} ON public.dragonbase_documents FOR INSERT WITH CHECK ({})").format(sql.Identifier(pname), sql.SQL(clause))
            elif cmd == "UPDATE":
                stmt = sql.SQL("CREATE POLICY {} ON public.dragonbase_documents FOR UPDATE USING ({}) WITH CHECK ({})").format(sql.Identifier(pname), sql.SQL(clause), sql.SQL(clause))
            else:
                stmt = sql.SQL("CREATE POLICY {} ON public.dragonbase_documents FOR DELETE USING ({})").format(sql.Identifier(pname), sql.SQL(clause))
            conn.execute(stmt)
        tables = conn.execute("""
            SELECT table_schema, table_name FROM information_schema.tables
            WHERE table_type='BASE TABLE' AND table_schema NOT IN ('information_schema','dragonbase_internal')
              AND table_schema NOT LIKE 'pg_%'
        """).fetchall()
        for item in tables:
            _install_realtime_trigger(core, conn, item["table_schema"], item["table_name"], str(project["id"]))
            # Secure-by-default: public/runtime roles see no rows until the project
            # owner creates an explicit policy. Service keys receive a separate
            # policy, but remain server-only and never bypass PostgreSQL RLS.
            table_ident = sql.SQL("{}.{}").format(sql.Identifier(item["table_schema"]), sql.Identifier(item["table_name"]))
            conn.execute(sql.SQL("ALTER TABLE {} ENABLE ROW LEVEL SECURITY").format(table_ident))
            conn.execute(sql.SQL("ALTER TABLE {} FORCE ROW LEVEL SECURITY").format(table_ident))
            conn.execute(sql.SQL("DROP POLICY IF EXISTS db_service_role_all ON {}").format(table_ident))
            conn.execute(sql.SQL(
                "CREATE POLICY db_service_role_all ON {} FOR ALL "
                "USING (current_setting('dragonbase.api_role', true) = 'service_role') "
                "WITH CHECK (current_setting('dragonbase.api_role', true) = 'service_role')"
            ).format(table_ident))
    _grant_runtime_access(core, project)


def initialize_extensions(core: Any) -> None:
    """Validate control tables and initialize only projects whose databases exist.

    An interrupted integration test or an externally removed database can leave a
    control-plane row behind. Such a stale project must be reported and skipped,
    not prevent the whole API from starting. The admin API can then delete or repair
    that project explicitly. Other initialization errors still fail startup.
    """
    _need_secrets()
    STORAGE_ROOT.mkdir(parents=True, exist_ok=True)
    BACKUP_ROOT.mkdir(parents=True, exist_ok=True)
    required = (
        "auth_users", "auth_sessions", "project_api_keys", "storage_buckets",
        "storage_objects", "audit_logs", "schema_migrations", "realtime_tickets", "webhooks",
        "platform_users", "platform_sessions", "organizations", "organization_memberships",
        "organization_invites", "platform_email_tokens", "rate_limit_buckets", "webhook_deliveries",
        "scheduled_jobs", "scheduled_job_runs",
    )
    with core._connect() as conn:
        missing = [name for name in required if conn.execute(
            "SELECT to_regclass(%s) AS object_name", (f"control.{name}",)
        ).fetchone()["object_name"] is None]
        if missing:
            raise RuntimeError(
                "Faltan tablas de servicios DragonBase: " + ", ".join(missing) +
                ". Ejecuta database/migrations/001_native_control_plane.sql y 005_multi_tenant_platform.sql como postgres."
            )
        projects = conn.execute(
            "SELECT id, name, slug, database_name FROM control.projects ORDER BY created_at"
        ).fetchall()
        existing_databases = {
            row["datname"] for row in conn.execute("SELECT datname FROM pg_database").fetchall()
        }

    for project in projects:
        if project["database_name"] not in existing_databases:
            logger.error(
                "Proyecto huérfano omitido durante el inicio: id=%s name=%s database=%s. "
                "La API seguirá disponible para que un administrador pueda reparar o eliminar el registro.",
                project["id"], project["name"], project["database_name"],
            )
            continue
        _ensure_project_surface(core, project)


def _audit(core: Any, project_id: str | None, actor: str, action: str, entity: str, details: dict[str, Any] | None = None) -> None:
    with core._connect() as conn:
        actor_type = "system" if actor in {"admin-key", "service"} else "user"
        audit_row = conn.execute(
            "INSERT INTO control.audit_logs(project_id,actor_type,actor_id,action,resource_type,resource_id,metadata) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id,created_at",
            (project_id, actor_type, actor[:180], action[:80], "platform", entity[:180], Jsonb(details or {})),
        ).fetchone()
        if project_id:
            # Queue only matching enabled HTTPS webhook registrations; delivery runs
            # asynchronously and uses a per-webhook encrypted signing secret.
            envelope = Jsonb({
                "audit_id": audit_row["id"], "actor_type": actor_type,
                "actor": actor[:180], "action": action[:80],
                "resource": entity[:180], "metadata": details or {},
            })
            conn.execute("""
                INSERT INTO control.webhook_deliveries(id,webhook_id,project_id,event_name,payload)
                SELECT gen_random_uuid(),w.id,w.project_id,%s,%s
                FROM control.webhooks w
                WHERE w.project_id=%s AND w.enabled=TRUE AND w.signing_secret_enc IS NOT NULL
                  AND (w.event=%s OR w.event='*')
            """, (action[:100], envelope, uuid.UUID(project_id), action[:100]))


def _api_key_context(core: Any, project_id: str, api_key: str | None, authorization: str | None) -> dict[str, Any]:
    if not api_key:
        raise HTTPException(401, "Falta X-DragonBase-API-Key.")
    hashed = security.digest_secret(api_key, API_PEPPER)
    with core._connect() as conn:
        row = conn.execute("""
            SELECT id, project_id, key_type AS kind, scopes, revoked_at, expires_at FROM control.project_api_keys
            WHERE project_id=%s AND key_hash=%s
        """, (uuid.UUID(project_id), hashed)).fetchone()
        if row and not row["revoked_at"]:
            conn.execute("UPDATE control.project_api_keys SET last_used_at=NOW() WHERE id=%s", (row["id"],))
    if not row or row["revoked_at"] or (row["expires_at"] and row["expires_at"] <= datetime.now(timezone.utc)):
        raise HTTPException(401, "API Key no válida, revocada o vencida.")
    token_claims = None
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(401, "Authorization debe usar Bearer.")
        try:
            token_claims = security.verify_token(token, JWT_SECRET, audience_project=project_id)
        except ValueError as exc:
            raise HTTPException(401, str(exc))
        try:
            session_id = uuid.UUID(token_claims["sid"])
            user_id = uuid.UUID(token_claims["sub"])
        except (KeyError, ValueError, TypeError):
            raise HTTPException(401, "El token no contiene una sesión válida.")
        with core._connect() as conn:
            user = conn.execute("""
                SELECT u.id, u.app_role, u.disabled, u.email, u.display_name
                FROM control.auth_users u
                JOIN control.auth_sessions s ON s.user_id=u.id
                WHERE u.id=%s AND u.project_id=%s AND s.id=%s AND s.project_id=%s
                  AND s.revoked_at IS NULL AND s.expires_at>NOW()
            """, (user_id, uuid.UUID(project_id), session_id, uuid.UUID(project_id))).fetchone()
        if not user or user["disabled"]:
            raise HTTPException(401, "La cuenta no existe, la sesión fue revocada o está deshabilitada.")
    return {
        "key_id": str(row["id"]), "kind": row["kind"], "scopes": list(row["scopes"]),
        "user_id": str(user["id"]) if token_claims else None,
        # The database is authoritative: a recently changed app_role takes effect
        # immediately instead of waiting for the access JWT to expire.
        "user_role": user["app_role"] if token_claims else "anon",
        "user_email": user["email"] if token_claims else None,
        "user_display_name": user["display_name"] if token_claims else None,
    }


def _require_scope(context: dict[str, Any], scope: str) -> None:
    if scope not in context["scopes"] and "*" not in context["scopes"]:
        raise HTTPException(403, f"La API Key no tiene el permiso {scope}.")


def _set_runtime_context(conn: psycopg.Connection, project_id: str, context: dict[str, Any]) -> None:
    conn.execute("SELECT set_config('dragonbase.project_id', %s, false)", (project_id,))
    conn.execute("SELECT set_config('dragonbase.user_id', %s, false)", (context["user_id"] or "",))
    conn.execute("SELECT set_config('dragonbase.user_role', %s, false)", (context["user_role"],))
    conn.execute("SELECT set_config('dragonbase.api_role', %s, false)", ("service_role" if context["kind"] == "service" else "anon",))


def _issue_auth_pair(core: Any, project_id: str, user: dict[str, Any]) -> dict[str, Any]:
    session_id = uuid.uuid4()
    access = security.issue_token({"sub": str(user["id"]), "sid": str(session_id), "project_id": project_id, "role": user["app_role"]}, JWT_SECRET, ACCESS_TTL)
    refresh = security.new_refresh_token()
    with core._connect() as conn:
        conn.execute("INSERT INTO control.auth_sessions(id,user_id,project_id,refresh_hash,expires_at) VALUES (%s,%s,%s,%s,%s)",
                     (session_id, user["id"], uuid.UUID(project_id), security.digest_secret(refresh, API_PEPPER), datetime.now(timezone.utc) + timedelta(days=REFRESH_TTL_DAYS)))
    return {"access_token": access, "token_type": "bearer", "expires_in": ACCESS_TTL,
            "refresh_token": refresh, "user": {"id": str(user["id"]), "email": user["email"], "display_name": user["display_name"], "role": user["app_role"]}}


def _client_row_values(core: Any, values: dict[str, Any], project: dict[str, Any], schema: str, table: str) -> tuple[list[str], list[Any]]:
    with core._project_db(project) as conn:
        keys = core._validated_values(conn, schema, table, values, allow_empty=True)
        params = core._adapt_values(conn, schema, table, values, keys)
    return keys, params


def _require_public_base_table(core: Any, conn: psycopg.Connection, schema: str, table: str) -> None:
    """Prevent the public CRUD API from exposing system objects or owner-executed views."""
    core._valid_identifier(schema, "esquema")
    core._valid_identifier(table, "tabla")
    if schema in {"information_schema", "dragonbase_internal"} or schema.startswith("pg_"):
        raise HTTPException(404, "Objeto no disponible en la API pública.")
    if schema == "public" and table == "dragonbase_documents":
        raise HTTPException(404, "Objeto interno no disponible en la API pública.")
    item = conn.execute("""
        SELECT c.relkind, c.relrowsecurity, c.relforcerowsecurity
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname=%s AND c.relname=%s
    """, (schema, table)).fetchone()
    if not item:
        raise HTTPException(404, f"No existe la tabla {schema}.{table}.")
    if item["relkind"] not in ("r", "p"):
        raise HTTPException(403, "La API pública solo expone tablas físicas protegidas por RLS; las vistas y otros objetos requieren una API de servidor.")
    if not item["relrowsecurity"] or not item["relforcerowsecurity"]:
        raise HTTPException(503, "La tabla no tiene RLS habilitado y forzado. DragonBase bloqueó el acceso público por seguridad.")


def _platform_realtime_session_valid(core: Any, project_id: str, claims: dict[str, Any]) -> bool:
    try:
        with core._connect() as conn:
            row = conn.execute("""
                SELECT 1
                FROM control.platform_sessions s
                JOIN control.platform_users u ON u.id=s.user_id
                JOIN control.projects p ON p.id=%s
                JOIN control.organization_memberships m ON m.organization_id=p.organization_id AND m.user_id=u.id
                JOIN control.organizations o ON o.id=p.organization_id
                WHERE s.id=%s AND s.user_id=%s AND s.revoked_at IS NULL AND s.expires_at>NOW()
                  AND u.disabled=FALSE AND u.email_verified_at IS NOT NULL AND o.status='active'
                  AND m.role IN ('owner','admin','developer')
            """, (uuid.UUID(project_id), uuid.UUID(claims["sid"]), uuid.UUID(claims["sub"]))).fetchone()
        return bool(row)
    except Exception:
        return False


def build_router(core: Any) -> APIRouter:
    router = APIRouter()

    def admin_project(project_id: str) -> dict[str, Any]:
        return core._project(project_id)

    @router.post("/api/v1/projects/{project_id}/api-keys", status_code=201, dependencies=[Depends(core._project_admin)])
    def create_api_key(project_id: str, payload: ApiKeyCreate):
        project = admin_project(project_id)
        kind = payload.kind
        public_default_scopes = ["data:read", "auth:signup", "auth:login"]
        service_default_scopes = ["data:read", "data:write", "auth:signup", "auth:login", "storage:read", "storage:write", "realtime:connect"]
        default_scopes = service_default_scopes if kind == "service" else public_default_scopes
        scopes = sorted(set(payload.scopes or default_scopes))
        allowed = {"data:read", "data:write", "auth:signup", "auth:login", "storage:read", "storage:write", "realtime:connect", "reports:export"}
        if set(scopes) - allowed:
            raise HTTPException(422, "La API Key contiene permisos no reconocidos.")
        if kind == "public" and "*" in scopes:
            raise HTTPException(422, "Una llave pública no puede usar wildcard.")
        raw = security.new_api_key(kind)
        key_id = uuid.uuid4()
        prefix = raw[:18]
        with core._connect() as conn:
            conn.execute("INSERT INTO control.project_api_keys(id,project_id,name,key_type,key_prefix,key_hash,scopes) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                         (key_id, uuid.UUID(project_id), payload.label.strip(), kind, prefix,
                          security.digest_secret(raw, API_PEPPER), scopes))
        _audit(core, project_id, "admin-key", "api_key.created", str(key_id), {"label": payload.label, "kind": kind, "scopes": scopes})
        return {"id": str(key_id), "label": payload.label, "kind": kind, "prefix": prefix, "scopes": scopes,
                "created_at": datetime.now(timezone.utc).isoformat(), "key": raw,
                "warning": "Copia esta llave ahora. DragonBase solo almacena su hash y no podrá mostrarla de nuevo."}

    @router.get("/api/v1/projects/{project_id}/api-keys", dependencies=[Depends(core._project_admin)])
    def list_api_keys(project_id: str):
        admin_project(project_id)
        with core._connect() as conn:
            rows = conn.execute("SELECT id,name AS label,key_type AS kind,key_prefix,scopes,created_at,last_used_at,revoked_at FROM control.project_api_keys WHERE project_id=%s ORDER BY created_at DESC", (uuid.UUID(project_id),)).fetchall()
        return jsonable_encoder({"items": rows})

    @router.delete("/api/v1/projects/{project_id}/api-keys/{key_id}", dependencies=[Depends(core._project_admin)])
    def revoke_api_key(project_id: str, key_id: str):
        admin_project(project_id)
        try: parsed = uuid.UUID(key_id)
        except ValueError: raise HTTPException(404, "API Key no encontrada.")
        with core._connect() as conn:
            row = conn.execute("UPDATE control.project_api_keys SET revoked_at=NOW() WHERE id=%s AND project_id=%s AND revoked_at IS NULL RETURNING id", (parsed, uuid.UUID(project_id))).fetchone()
        if not row: raise HTTPException(404, "API Key no encontrada o ya revocada.")
        _audit(core, project_id, "admin-key", "api_key.revoked", key_id)
        return {"revoked": True, "id": key_id}

    @router.post("/api/v1/public/{project_id}/reports/pdf")
    def public_project_report_legacy(
        project_id: str,
        payload: core.ReportCreate,
        api_key: str | None = Header(default=None, alias="X-DragonBase-API-Key"),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ):
        """Reject legacy immediate exports so public clients cannot bypass secure release."""
        admin_project(project_id)
        context = _api_key_context(core, project_id, api_key, authorization)
        _require_scope(context, "reports:export")
        if context["kind"] == "public" and not context.get("user_id"):
            raise HTTPException(401, "La exportación requiere una sesión de usuario autenticada.")
        raise HTTPException(410, "La exportación inmediata fue deshabilitada. Usa /reports/secure/request con propietario verificado y descarga de un solo uso.")

    @router.post("/api/v1/public/{project_id}/reports/secure/request")
    def public_secure_report_request(
        project_id: str,
        payload: core.SecureReportCreate,
        api_key: str | None = Header(default=None, alias="X-DragonBase-API-Key"),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ):
        """Prepare a secure export under the authenticated client's RLS identity."""
        admin_project(project_id)
        context = _api_key_context(core, project_id, api_key, authorization)
        _require_scope(context, "reports:export")
        if context["kind"] == "public" and not context.get("user_id"):
            raise HTTPException(401, "La exportación con una llave pública requiere una sesión autenticada.")
        if context.get("user_email") and str(payload.owner_email).lower() != str(context["user_email"]).lower():
            raise HTTPException(403, "El correo del propietario debe coincidir con la cuenta autenticada.")
        return core._request_secure_project_report(project_id, payload, runtime_context=context)

    @router.post("/api/v1/public/{project_id}/reports/secure/{report_id}/verify-owner")
    def public_verify_secure_report_owner(
        project_id: str, report_id: str, payload: core.ReportOwnerVerify,
        api_key: str | None = Header(default=None, alias="X-DragonBase-API-Key"),
        authorization: str | None = Header(default=None, alias="Authorization"),
    ):
        admin_project(project_id)
        context = _api_key_context(core, project_id, api_key, authorization)
        _require_scope(context, "reports:export")
        if context["kind"] == "public" and not context.get("user_id"):
            raise HTTPException(401, "La verificación requiere una sesión de usuario autenticada.")
        return core._verify_secure_report_owner(project_id, report_id, payload, actor_email=context.get("user_email"))

    @router.post("/api/v1/public/{project_id}/auth/signup", status_code=201)
    def auth_signup(project_id: str, payload: AuthSignup, request: Request,
                    api_key: str | None = Header(default=None, alias="X-DragonBase-API-Key")):
        admin_project(project_id)
        _rate_limit(core, "project-auth-signup", request, f"{project_id}:{payload.email}", limit=10, window_seconds=3600)
        context = _api_key_context(core, project_id, api_key, None)
        _require_scope(context, "auth:signup")
        try: password_hash = security.hash_password(payload.password)
        except ValueError as exc: raise HTTPException(422, str(exc))
        display_name = payload.display_name.strip()
        if not display_name:
            raise HTTPException(422, "El nombre visible no puede estar vacío.")
        user = {"id": uuid.uuid4(), "email": str(payload.email).lower(), "display_name": display_name, "app_role": "authenticated"}
        try:
            with core._connect() as conn:
                conn.execute("INSERT INTO control.auth_users(id,project_id,email,display_name,password_hash,app_role) VALUES (%s,%s,%s,%s,%s,%s)",
                             (user["id"], uuid.UUID(project_id), user["email"], user["display_name"], password_hash, user["app_role"]))
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409, "Ya existe una cuenta con ese correo en este proyecto.")
        pair = _issue_auth_pair(core, project_id, user)
        _audit(core, project_id, user["email"], "auth.signup", "auth_user", {"user_id": str(user["id"])})
        return pair

    @router.post("/api/v1/public/{project_id}/auth/login")
    def auth_login(project_id: str, payload: AuthLogin, request: Request,
                   api_key: str | None = Header(default=None, alias="X-DragonBase-API-Key")):
        admin_project(project_id)
        context = _api_key_context(core, project_id, api_key, None)
        _require_scope(context, "auth:login")
        _rate_limit(core, "project-auth-login", request, f"{project_id}:{str(payload.email).lower()}", limit=10, window_seconds=900)
        with core._connect() as conn:
            user = conn.execute("SELECT id,email,display_name,password_hash,app_role,disabled FROM control.auth_users WHERE project_id=%s AND lower(email)=lower(%s)",
                                (uuid.UUID(project_id), str(payload.email))).fetchone()
        if not user or user["disabled"] or not security.verify_password(payload.password, user["password_hash"]):
            raise HTTPException(401, "Correo o contraseña incorrectos.")
        pair = _issue_auth_pair(core, project_id, user)
        _audit(core, project_id, user["email"], "auth.login", "auth_session")
        return pair

    @router.post("/api/v1/public/{project_id}/auth/refresh")
    def auth_refresh(project_id: str, payload: RefreshRequest,
                     api_key: str | None = Header(default=None, alias="X-DragonBase-API-Key")):
        admin_project(project_id)
        ctx = _api_key_context(core, project_id, api_key, None); _require_scope(ctx, "auth:login")
        digest = security.digest_secret(payload.refresh_token, API_PEPPER)
        with core._connect() as conn:
            session = conn.execute("""
                WITH revoked AS (
                    UPDATE control.auth_sessions AS s SET revoked_at=NOW()
                    WHERE s.refresh_hash=%s AND s.project_id=%s AND s.revoked_at IS NULL
                      AND s.expires_at>NOW()
                      AND EXISTS (SELECT 1 FROM control.auth_users u WHERE u.id=s.user_id AND u.disabled=FALSE)
                    RETURNING s.id AS session_id, s.user_id
                )
                SELECT r.session_id,u.id,u.email,u.display_name,u.app_role,u.disabled
                FROM revoked r JOIN control.auth_users u ON u.id=r.user_id
            """, (digest, uuid.UUID(project_id))).fetchone()
        if not session: raise HTTPException(401, "Refresh token inválido, revocado o vencido.")
        return _issue_auth_pair(core, project_id, session)

    @router.post("/api/v1/public/{project_id}/auth/logout")
    def auth_logout(project_id: str, payload: RefreshRequest,
                    api_key: str | None = Header(default=None, alias="X-DragonBase-API-Key")):
        admin_project(project_id); ctx = _api_key_context(core, project_id, api_key, None); _require_scope(ctx, "auth:login")
        digest = security.digest_secret(payload.refresh_token, API_PEPPER)
        with core._connect() as conn:
            conn.execute("UPDATE control.auth_sessions SET revoked_at=NOW() WHERE refresh_hash=%s AND project_id=%s AND revoked_at IS NULL", (digest, uuid.UUID(project_id)))
        return {"logged_out": True}

    @router.get("/api/v1/auth/me")
    def auth_me(authorization: str | None = Header(default=None, alias="Authorization")):
        if not authorization: raise HTTPException(401, "Falta Bearer token.")
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer": raise HTTPException(401, "Authorization debe usar Bearer.")
        try: claims = security.verify_token(token, JWT_SECRET)
        except ValueError as exc: raise HTTPException(401, str(exc))
        try:
            user_id, project_id, session_id = uuid.UUID(claims["sub"]), uuid.UUID(claims["project_id"]), uuid.UUID(claims["sid"])
        except (KeyError, ValueError, TypeError):
            raise HTTPException(401, "El token no contiene una sesión válida.")
        with core._connect() as conn:
            user = conn.execute("""
                SELECT u.id,u.email,u.display_name,u.app_role,u.created_at
                FROM control.auth_users u
                JOIN control.auth_sessions s ON s.user_id=u.id
                WHERE u.id=%s AND u.project_id=%s AND u.disabled=FALSE
                  AND s.id=%s AND s.project_id=%s AND s.revoked_at IS NULL AND s.expires_at>NOW()
            """, (user_id, project_id, session_id, project_id)).fetchone()
        if not user: raise HTTPException(401, "Usuario o sesión no disponible.")
        return jsonable_encoder({"user": user, "project_id": claims["project_id"]})

    @router.get("/api/v1/projects/{project_id}/auth/users", dependencies=[Depends(core._project_admin)])
    def list_auth_users(project_id: str):
        admin_project(project_id)
        with core._connect() as conn:
            rows = conn.execute("SELECT id,email,display_name,app_role,disabled,created_at FROM control.auth_users WHERE project_id=%s ORDER BY created_at DESC", (uuid.UUID(project_id),)).fetchall()
        return jsonable_encoder({"items": rows})

    @router.patch("/api/v1/projects/{project_id}/auth/users/{user_id}", dependencies=[Depends(core._project_admin)])
    def update_auth_user(project_id: str, user_id: str, payload: AuthUserUpdate):
        admin_project(project_id)
        try: parsed = uuid.UUID(user_id)
        except ValueError: raise HTTPException(404, "Usuario no encontrado.")
        if payload.app_role is not None and not re.fullmatch(r"[a-z][a-z0-9_-]{1,30}", payload.app_role):
            raise HTTPException(422, "El rol solo admite letras minúsculas, números, guion y guion bajo.")
        if payload.app_role is None and payload.disabled is None:
            raise HTTPException(422, "Indica app_role o disabled.")
        assignments, params = [], []
        if payload.app_role is not None:
            assignments.append("app_role=%s"); params.append(payload.app_role)
        if payload.disabled is not None:
            assignments.append("disabled=%s"); params.append(payload.disabled)
        params.extend([parsed, uuid.UUID(project_id)])
        with core._connect() as conn:
            row = conn.execute(f"UPDATE control.auth_users SET {', '.join(assignments)} WHERE id=%s AND project_id=%s RETURNING id,email,display_name,app_role,disabled,created_at", params).fetchone()
            if row and payload.disabled is True:
                conn.execute("UPDATE control.auth_sessions SET revoked_at=NOW() WHERE user_id=%s AND project_id=%s AND revoked_at IS NULL", (parsed, uuid.UUID(project_id)))
        if not row: raise HTTPException(404, "Usuario no encontrado.")
        _audit(core, project_id, "admin-key", "auth.user.updated", user_id, payload.model_dump(exclude_none=True))
        return jsonable_encoder(row)

    @router.post("/api/v1/projects/{project_id}/rls", status_code=201, dependencies=[Depends(core._project_admin)])
    def create_rls_policy(project_id: str, payload: RlsPolicyCreate):
        project = admin_project(project_id)
        schema = core._valid_identifier(payload.schema, "esquema")
        table = core._valid_identifier(payload.table, "tabla")
        name = core._valid_identifier(payload.name, "política")
        if schema in {"information_schema", "control", "dragonbase_internal"} or schema.startswith("pg_"):
            raise HTTPException(403, "Las políticas de DragonBase solo pueden administrarse en esquemas de usuario.")
        if payload.mode == "public_read" and payload.command != "SELECT":
            raise HTTPException(422, "public_read solo puede utilizarse con SELECT.")
        if payload.mode == "owner":
            if not payload.owner_column: raise HTTPException(422, "owner requiere owner_column.")
            core._valid_identifier(payload.owner_column, "columna de propietario")
        if payload.mode == "app_role" and (not payload.app_role or not re.fullmatch(r"[a-z][a-z0-9_-]{1,30}", payload.app_role)):
            raise HTTPException(422, "app_role no válido.")
        with core._project_db(project) as conn:
            if not core._table_exists(conn, schema, table): raise HTTPException(404, "La tabla no existe.")
            meta = core._table_metadata(conn, schema, table)
            if payload.owner_column and payload.owner_column not in {c["name"] for c in meta["columns"]}:
                raise HTTPException(422, "La columna de propietario no existe en la tabla.")
            if payload.mode == "public_read": expr = sql.SQL("TRUE")
            elif payload.mode == "authenticated": expr = sql.SQL("NULLIF(current_setting('dragonbase.user_id', true), '') IS NOT NULL")
            elif payload.mode == "owner": expr = sql.SQL("{}::text = NULLIF(current_setting('dragonbase.user_id', true), '')").format(sql.Identifier(payload.owner_column))
            elif payload.mode == "service_role": expr = sql.SQL("current_setting('dragonbase.api_role', true) = 'service_role'")
            else: expr = sql.SQL("current_setting('dragonbase.user_role', true) = {}").format(sql.Literal(payload.app_role))
            cmd = payload.command
            conn.execute(sql.SQL("ALTER TABLE {}.{} ENABLE ROW LEVEL SECURITY").format(sql.Identifier(schema), sql.Identifier(table)))
            conn.execute(sql.SQL("ALTER TABLE {}.{} FORCE ROW LEVEL SECURITY").format(sql.Identifier(schema), sql.Identifier(table)))
            conn.execute(sql.SQL("DROP POLICY IF EXISTS {} ON {}.{}").format(sql.Identifier(name), sql.Identifier(schema), sql.Identifier(table)))
            if cmd == "SELECT": stmt = sql.SQL("CREATE POLICY {} ON {}.{} FOR SELECT USING ({})").format(sql.Identifier(name), sql.Identifier(schema), sql.Identifier(table), expr)
            elif cmd == "INSERT": stmt = sql.SQL("CREATE POLICY {} ON {}.{} FOR INSERT WITH CHECK ({})").format(sql.Identifier(name), sql.Identifier(schema), sql.Identifier(table), expr)
            elif cmd == "DELETE": stmt = sql.SQL("CREATE POLICY {} ON {}.{} FOR DELETE USING ({})").format(sql.Identifier(name), sql.Identifier(schema), sql.Identifier(table), expr)
            elif cmd == "UPDATE": stmt = sql.SQL("CREATE POLICY {} ON {}.{} FOR UPDATE USING ({}) WITH CHECK ({})").format(sql.Identifier(name), sql.Identifier(schema), sql.Identifier(table), expr, expr)
            else: stmt = sql.SQL("CREATE POLICY {} ON {}.{} FOR ALL USING ({}) WITH CHECK ({})").format(sql.Identifier(name), sql.Identifier(schema), sql.Identifier(table), expr, expr)
            conn.execute(stmt)
        _audit(core, project_id, "admin-key", "rls.policy.created", f"{schema}.{table}.{name}", {"command": payload.command, "mode": payload.mode})
        return {"created": True, "schema": schema, "table": table, "name": name, "command": cmd, "mode": payload.mode}

    @router.get("/api/v1/projects/{project_id}/rls", dependencies=[Depends(core._project_admin)])
    def list_rls_policies(project_id: str):
        project = admin_project(project_id)
        with core._project_db(project) as conn:
            rows = conn.execute("SELECT schemaname AS schema, tablename AS table, policyname AS name, permissive, roles, cmd AS command, qual AS using, with_check FROM pg_policies ORDER BY schemaname,tablename,policyname").fetchall()
        return jsonable_encoder({"items": rows})

    @router.delete("/api/v1/projects/{project_id}/rls/{schema}/{table}/{policy_name}", dependencies=[Depends(core._project_admin)])
    def delete_rls_policy(project_id: str, schema: str, table: str, policy_name: str):
        project = admin_project(project_id)
        for value, label in [(schema,"esquema"),(table,"tabla"),(policy_name,"política")]: core._valid_identifier(value,label)
        with core._project_db(project) as conn:
            conn.execute(sql.SQL("DROP POLICY IF EXISTS {} ON {}.{}").format(sql.Identifier(policy_name),sql.Identifier(schema),sql.Identifier(table)))
        _audit(core, project_id, "admin-key", "rls.policy.deleted", f"{schema}.{table}.{policy_name}")
        return {"deleted": True}

    @router.get("/api/v1/projects/{project_id}/storage/buckets", dependencies=[Depends(core._project_admin)])
    def list_buckets(project_id: str):
        admin_project(project_id)
        with core._connect() as conn:
            rows = conn.execute("SELECT id,name,public,max_file_size,allowed_mime_types,created_at FROM control.storage_buckets WHERE project_id=%s ORDER BY name", (uuid.UUID(project_id),)).fetchall()
        return jsonable_encoder({"items": rows})

    @router.post("/api/v1/projects/{project_id}/storage/buckets", status_code=201, dependencies=[Depends(core._project_admin)])
    def create_bucket(project_id: str, payload: BucketCreate):
        admin_project(project_id)
        name = payload.name.strip().lower()
        if not BUCKET_RE.fullmatch(name): raise HTTPException(422, "Nombre de bucket no válido.")
        with core._connect() as conn:
            try:
                row = conn.execute("INSERT INTO control.storage_buckets(id,project_id,name,public,max_file_size,allowed_mime_types) VALUES (%s,%s,%s,%s,%s,%s) RETURNING id,name,public,max_file_size,allowed_mime_types,created_at",
                                   (uuid.uuid4(), uuid.UUID(project_id), name, payload.public, payload.max_file_size, payload.allowed_mime_types)).fetchone()
            except psycopg.errors.UniqueViolation: raise HTTPException(409, "Ya existe un bucket con ese nombre.")
        _audit(core, project_id, "admin-key", "storage.bucket.created", name, {"public": payload.public})
        return jsonable_encoder(row)

    @router.delete("/api/v1/projects/{project_id}/storage/buckets/{bucket}", dependencies=[Depends(core._project_admin)])
    def delete_bucket(project_id: str, bucket: str):
        admin_project(project_id)
        with core._connect() as conn:
            deleted = conn.execute("DELETE FROM control.storage_buckets WHERE project_id=%s AND name=%s RETURNING id", (uuid.UUID(project_id), bucket)).fetchone()
            if not deleted:
                raise HTTPException(404, "Bucket no encontrado.")
            rows = conn.execute("SELECT storage_path FROM control.storage_objects WHERE project_id=%s AND bucket=%s", (uuid.UUID(project_id), bucket)).fetchall()
            conn.execute("DELETE FROM control.storage_objects WHERE project_id=%s AND bucket=%s", (uuid.UUID(project_id), bucket))
        for item in rows:
            try: (STORAGE_ROOT / item["storage_path"]).unlink(missing_ok=True)
            except OSError: pass
        _audit(core, project_id, "admin-key", "storage.bucket.deleted", bucket)
        return {"deleted": True, "objects": len(rows)}

    @router.get("/api/v1/public/{project_id}/storage/{bucket}")
    def list_storage_objects(project_id: str, bucket: str, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
                             api_key: str | None = Header(default=None, alias="X-DragonBase-API-Key"),
                             authorization: str | None = Header(default=None, alias="Authorization")):
        admin_project(project_id); ctx = _api_key_context(core, project_id, api_key, authorization); _require_scope(ctx, "storage:read")
        with core._connect() as conn:
            bucket_row = conn.execute("SELECT public FROM control.storage_buckets WHERE project_id=%s AND name=%s", (uuid.UUID(project_id), bucket)).fetchone()
            if not bucket_row: raise HTTPException(404, "Bucket no encontrado.")
            if bucket_row["public"] or ctx["kind"] == "service":
                rows = conn.execute("SELECT object_key,content_type,size_bytes,etag,created_at FROM control.storage_objects WHERE project_id=%s AND bucket=%s ORDER BY object_key LIMIT %s OFFSET %s",
                                    (uuid.UUID(project_id), bucket, limit, offset)).fetchall()
            else:
                if not ctx["user_id"]: raise HTTPException(403, "El bucket es privado y requiere usuario autenticado o service key.")
                rows = conn.execute("SELECT object_key,content_type,size_bytes,etag,created_at FROM control.storage_objects WHERE project_id=%s AND bucket=%s AND owner_id=%s ORDER BY object_key LIMIT %s OFFSET %s",
                                    (uuid.UUID(project_id), bucket, uuid.UUID(ctx["user_id"]), limit, offset)).fetchall()
        return jsonable_encoder({"items": rows, "limit": limit, "offset": offset})

    @router.put("/api/v1/public/{project_id}/storage/{bucket}/{object_key:path}", status_code=201)
    async def upload_storage_object(project_id: str, bucket: str, object_key: str, file: UploadFile = File(...),
                                    api_key: str | None = Header(default=None, alias="X-DragonBase-API-Key"),
                                    authorization: str | None = Header(default=None, alias="Authorization")):
        admin_project(project_id); ctx = _api_key_context(core, project_id, api_key, authorization); _require_scope(ctx, "storage:write")
        if ctx["kind"] != "service" and not ctx["user_id"]: raise HTTPException(403, "La subida requiere usuario autenticado o service key.")
        key_parts = object_key.replace("\\", "/").split("/")
        if not key_parts or any(part in ("", ".", "..") for part in key_parts) or len(object_key) > 800:
            raise HTTPException(422, "Ruta de objeto no válida.")
        safe_key = "/".join(key_parts)
        content = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(content) > MAX_UPLOAD_BYTES: raise HTTPException(413, "El archivo supera el límite global de DragonBase.")
        content_type = file.content_type or "application/octet-stream"
        with core._connect() as conn:
            bucket_row = conn.execute("SELECT public,max_file_size,allowed_mime_types FROM control.storage_buckets WHERE project_id=%s AND name=%s", (uuid.UUID(project_id), bucket)).fetchone()
            if not bucket_row: raise HTTPException(404, "Bucket no encontrado.")
            if len(content) > bucket_row["max_file_size"]: raise HTTPException(413, "El archivo supera el límite configurado del bucket.")
            if bucket_row["allowed_mime_types"] and content_type not in bucket_row["allowed_mime_types"]: raise HTTPException(415, "Tipo MIME no permitido por el bucket.")
        project_dir = STORAGE_ROOT / project_id / bucket
        project_dir.mkdir(parents=True, exist_ok=True)
        object_id = uuid.uuid4()
        storage_rel = Path(project_id) / bucket / f"{object_id.hex}.blob"
        target = STORAGE_ROOT / storage_rel
        target.write_bytes(content)
        digest = hashlib.sha256(content).hexdigest()
        try:
            with core._connect() as conn:
                old = conn.execute("SELECT storage_path,owner_id FROM control.storage_objects WHERE project_id=%s AND bucket=%s AND object_key=%s", (uuid.UUID(project_id), bucket, safe_key)).fetchone()
                if old and ctx["kind"] != "service" and str(old["owner_id"] or "") != str(ctx["user_id"]):
                    raise HTTPException(403, "No puedes reemplazar un objeto que pertenece a otro usuario.")
                conn.execute("""
                    INSERT INTO control.storage_objects(id,project_id,bucket,object_key,storage_path,owner_id,content_type,size_bytes,etag)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT(project_id,bucket,object_key) DO UPDATE SET id=EXCLUDED.id,storage_path=EXCLUDED.storage_path,
                    owner_id=EXCLUDED.owner_id,content_type=EXCLUDED.content_type,size_bytes=EXCLUDED.size_bytes,etag=EXCLUDED.etag,created_at=NOW()
                """, (object_id, uuid.UUID(project_id), bucket, safe_key, str(storage_rel), uuid.UUID(ctx["user_id"]) if ctx["user_id"] else None, content_type, len(content), digest))
        except Exception:
            target.unlink(missing_ok=True)
            raise
        if old:
            try: (STORAGE_ROOT / old["storage_path"]).unlink(missing_ok=True)
            except OSError: pass
        _audit(core, project_id, ctx["user_id"] or ctx["kind"], "storage.object.uploaded", f"{bucket}/{safe_key}", {"size": len(content), "content_type": content_type})
        return {"uploaded": True, "bucket": bucket, "key": safe_key, "size": len(content), "etag": digest}

    @router.get("/api/v1/public/{project_id}/storage/{bucket}/{object_key:path}")
    def download_storage_object(project_id: str, bucket: str, object_key: str,
                                api_key: str | None = Header(default=None, alias="X-DragonBase-API-Key"),
                                authorization: str | None = Header(default=None, alias="Authorization")):
        admin_project(project_id); ctx = _api_key_context(core, project_id, api_key, authorization); _require_scope(ctx, "storage:read")
        with core._connect() as conn:
            bucket_row = conn.execute("SELECT public FROM control.storage_buckets WHERE project_id=%s AND name=%s", (uuid.UUID(project_id), bucket)).fetchone()
            obj = conn.execute("SELECT storage_path,content_type FROM control.storage_objects WHERE project_id=%s AND bucket=%s AND object_key=%s", (uuid.UUID(project_id), bucket, object_key)).fetchone()
        if not bucket_row or not obj: raise HTTPException(404, "Objeto no encontrado.")
        if not bucket_row["public"] and ctx["kind"] != "service":
            if not ctx["user_id"]: raise HTTPException(403, "El objeto es privado.")
            with core._connect() as conn:
                owner = conn.execute("SELECT owner_id FROM control.storage_objects WHERE project_id=%s AND bucket=%s AND object_key=%s", (uuid.UUID(project_id), bucket, object_key)).fetchone()
            if not owner or str(owner["owner_id"] or "") != str(ctx["user_id"]): raise HTTPException(404, "Objeto no encontrado.")
        path = (STORAGE_ROOT / obj["storage_path"]).resolve()
        if STORAGE_ROOT.resolve() not in path.parents or not path.is_file(): raise HTTPException(404, "Archivo no disponible.")
        return FileResponse(path, media_type=obj["content_type"], filename=Path(object_key).name)

    @router.delete("/api/v1/public/{project_id}/storage/{bucket}/{object_key:path}")
    def delete_storage_object(project_id: str, bucket: str, object_key: str,
                              api_key: str | None = Header(default=None, alias="X-DragonBase-API-Key"),
                              authorization: str | None = Header(default=None, alias="Authorization")):
        admin_project(project_id); ctx = _api_key_context(core, project_id, api_key, authorization); _require_scope(ctx, "storage:write")
        if ctx["kind"] != "service" and not ctx["user_id"]: raise HTTPException(403, "La eliminación requiere usuario autenticado o service key.")
        with core._connect() as conn:
            if ctx["kind"] == "service":
                row = conn.execute("DELETE FROM control.storage_objects WHERE project_id=%s AND bucket=%s AND object_key=%s RETURNING storage_path", (uuid.UUID(project_id), bucket, object_key)).fetchone()
            else:
                row = conn.execute("DELETE FROM control.storage_objects WHERE project_id=%s AND bucket=%s AND object_key=%s AND owner_id=%s RETURNING storage_path", (uuid.UUID(project_id), bucket, object_key, uuid.UUID(ctx["user_id"]))).fetchone()
        if not row: raise HTTPException(404, "Objeto no encontrado.")
        try: (STORAGE_ROOT / row["storage_path"]).unlink(missing_ok=True)
        except OSError: pass
        _audit(core, project_id, ctx["user_id"] or "service", "storage.object.deleted", f"{bucket}/{object_key}")
        return {"deleted": True}

    @router.get("/api/v1/public/{project_id}/data/{schema}/{table}")
    def client_select(project_id: str, schema: str, table: str, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
                      api_key: str | None = Header(default=None, alias="X-DragonBase-API-Key"),
                      authorization: str | None = Header(default=None, alias="Authorization")):
        project = admin_project(project_id); ctx = _api_key_context(core, project_id, api_key, authorization); _require_scope(ctx, "data:read")
        core._valid_identifier(schema, "esquema"); core._valid_identifier(table, "tabla")
        try:
            with _runtime_connect(core, project) as conn:
                _set_runtime_context(conn, project_id, ctx)
                _require_public_base_table(core, conn, schema, table)
                meta = core._table_metadata(conn, schema, table)
                order = sql.SQL(" ORDER BY {} ").format(sql.Identifier(meta["primary_key"][0])) if meta["primary_key"] else sql.SQL(" ")
                rows = conn.execute(sql.SQL("SELECT * FROM {}.{}{}LIMIT %s OFFSET %s").format(sql.Identifier(schema), sql.Identifier(table), order), (limit, offset)).fetchall()
        except psycopg.errors.InsufficientPrivilege: raise HTTPException(403, "RLS bloqueó la consulta: crea una política que permita esta operación.")
        return jsonable_encoder({"items": rows, "metadata": meta, "limit": limit, "offset": offset})

    @router.post("/api/v1/public/{project_id}/data/{schema}/{table}", status_code=201)
    def client_insert(project_id: str, schema: str, table: str, payload: core.RowCreate,
                      api_key: str | None = Header(default=None, alias="X-DragonBase-API-Key"),
                      authorization: str | None = Header(default=None, alias="Authorization")):
        project = admin_project(project_id); ctx = _api_key_context(core, project_id, api_key, authorization); _require_scope(ctx, "data:write")
        core._valid_identifier(schema, "esquema"); core._valid_identifier(table, "tabla")
        try:
            with _runtime_connect(core, project) as conn:
                _set_runtime_context(conn, project_id, ctx)
                _require_public_base_table(core, conn, schema, table)
                keys = core._validated_values(conn, schema, table, payload.values, allow_empty=True)
                if keys:
                    stmt = sql.SQL("INSERT INTO {}.{} ({}) VALUES ({}) RETURNING *").format(sql.Identifier(schema),sql.Identifier(table),sql.SQL(",").join(map(sql.Identifier,keys)),sql.SQL(",").join(sql.Placeholder() for _ in keys))
                    row = conn.execute(stmt, core._adapt_values(conn,schema,table,payload.values,keys)).fetchone()
                else:
                    row = conn.execute(sql.SQL("INSERT INTO {}.{} DEFAULT VALUES RETURNING *").format(sql.Identifier(schema),sql.Identifier(table))).fetchone()
        except psycopg.errors.InsufficientPrivilege: raise HTTPException(403, "RLS bloqueó la inserción: crea una política WITH CHECK.")
        return jsonable_encoder(row)

    @router.patch("/api/v1/public/{project_id}/data/{schema}/{table}/{row_id}")
    def client_update(project_id: str, schema: str, table: str, row_id: str, payload: core.RowUpdate,
                      api_key: str | None = Header(default=None, alias="X-DragonBase-API-Key"),
                      authorization: str | None = Header(default=None, alias="Authorization")):
        project = admin_project(project_id); ctx = _api_key_context(core, project_id, api_key, authorization); _require_scope(ctx, "data:write")
        try:
            with _runtime_connect(core, project) as conn:
                _set_runtime_context(conn, project_id, ctx)
                _require_public_base_table(core, conn, schema, table)
                meta = core._table_metadata(conn, schema, table)
                if len(meta["primary_key"]) != 1: raise HTTPException(409, "La API REST requiere una clave primaria simple.")
                keys = core._validated_values(conn, schema, table, payload.values)
                pk = meta["primary_key"][0]; keys = [k for k in keys if k != pk]
                if not keys: raise HTTPException(422, "No hay campos para actualizar.")
                assignments = sql.SQL(",").join(sql.SQL("{}=%s").format(sql.Identifier(k)) for k in keys)
                row = conn.execute(sql.SQL("UPDATE {}.{} SET {} WHERE {}::text=%s RETURNING *").format(sql.Identifier(schema),sql.Identifier(table),assignments,sql.Identifier(pk)), core._adapt_values(conn,schema,table,payload.values,keys)+[row_id]).fetchone()
        except psycopg.errors.InsufficientPrivilege: raise HTTPException(403, "RLS bloqueó la actualización.")
        if not row: raise HTTPException(404, "Registro no encontrado o no visible por RLS.")
        return jsonable_encoder(row)

    @router.delete("/api/v1/public/{project_id}/data/{schema}/{table}/{row_id}")
    def client_delete(project_id: str, schema: str, table: str, row_id: str,
                      api_key: str | None = Header(default=None, alias="X-DragonBase-API-Key"),
                      authorization: str | None = Header(default=None, alias="Authorization")):
        project = admin_project(project_id); ctx = _api_key_context(core, project_id, api_key, authorization); _require_scope(ctx, "data:write")
        try:
            with _runtime_connect(core, project) as conn:
                _set_runtime_context(conn, project_id, ctx)
                _require_public_base_table(core, conn, schema, table)
                meta = core._table_metadata(conn, schema, table)
                if len(meta["primary_key"]) != 1: raise HTTPException(409, "La API REST requiere una clave primaria simple.")
                pk = meta["primary_key"][0]
                row = conn.execute(sql.SQL("DELETE FROM {}.{} WHERE {}::text=%s RETURNING {}::text AS id").format(sql.Identifier(schema),sql.Identifier(table),sql.Identifier(pk),sql.Identifier(pk)), (row_id,)).fetchone()
        except psycopg.errors.InsufficientPrivilege: raise HTTPException(403, "RLS bloqueó la eliminación.")
        if not row: raise HTTPException(404, "Registro no encontrado o no visible por RLS.")
        return {"deleted": True, "id": row["id"]}

    @router.get("/api/v1/public/{project_id}/documents/{collection}")
    def document_list(project_id: str, collection: str, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
                      api_key: str | None = Header(default=None, alias="X-DragonBase-API-Key"),
                      authorization: str | None = Header(default=None, alias="Authorization")):
        project = admin_project(project_id); ctx = _api_key_context(core, project_id, api_key, authorization); _require_scope(ctx, "data:read")
        if not ctx["user_id"] and ctx["kind"] != "service": raise HTTPException(401, "Document DB requiere usuario autenticado o service key.")
        if not COLLECTION_RE.fullmatch(collection): raise HTTPException(422, "Colección no válida.")
        with _runtime_connect(core, project) as conn:
            _set_runtime_context(conn, project_id, ctx)
            if ctx["kind"] == "service":
                rows = conn.execute("SELECT document_id,data,created_at,updated_at FROM public.dragonbase_documents WHERE collection=%s ORDER BY updated_at DESC LIMIT %s OFFSET %s", (collection, limit, offset)).fetchall()
            else:
                rows = conn.execute("SELECT document_id,data,created_at,updated_at FROM public.dragonbase_documents WHERE collection=%s AND owner_id=%s ORDER BY updated_at DESC LIMIT %s OFFSET %s", (collection, uuid.UUID(ctx["user_id"]), limit, offset)).fetchall()
        return jsonable_encoder({"items": rows, "limit": limit, "offset": offset})

    @router.put("/api/v1/public/{project_id}/documents/{collection}/{document_id}")
    def document_upsert(project_id: str, collection: str, document_id: str, payload: DocumentWrite,
                        api_key: str | None = Header(default=None, alias="X-DragonBase-API-Key"),
                        authorization: str | None = Header(default=None, alias="Authorization")):
        project = admin_project(project_id); ctx = _api_key_context(core, project_id, api_key, authorization); _require_scope(ctx, "data:write")
        if not ctx["user_id"] and ctx["kind"] != "service": raise HTTPException(401, "Document DB requiere usuario autenticado o service key.")
        if not COLLECTION_RE.fullmatch(collection): raise HTTPException(422, "Colección no válida.")
        try: doc_id = uuid.UUID(document_id)
        except ValueError: raise HTTPException(422, "document_id debe ser UUID.")
        with _runtime_connect(core, project) as conn:
            _set_runtime_context(conn, project_id, ctx)
            row = conn.execute("""
                INSERT INTO public.dragonbase_documents(collection,document_id,owner_id,data)
                VALUES (%s,%s,%s,%s) ON CONFLICT(collection,document_id,owner_id)
                DO UPDATE SET data=EXCLUDED.data,updated_at=NOW()
                RETURNING document_id,data,created_at,updated_at
            """, (collection, doc_id, uuid.UUID(ctx["user_id"]) if ctx["user_id"] else uuid.UUID(int=0), Jsonb(payload.data))).fetchone()
        return jsonable_encoder(row)

    @router.delete("/api/v1/public/{project_id}/documents/{collection}/{document_id}")
    def document_delete(project_id: str, collection: str, document_id: str,
                        api_key: str | None = Header(default=None, alias="X-DragonBase-API-Key"),
                        authorization: str | None = Header(default=None, alias="Authorization")):
        project = admin_project(project_id); ctx = _api_key_context(core, project_id, api_key, authorization); _require_scope(ctx, "data:write")
        if not ctx["user_id"] and ctx["kind"] != "service": raise HTTPException(401, "Document DB requiere usuario autenticado o service key.")
        if not COLLECTION_RE.fullmatch(collection): raise HTTPException(422, "Colección no válida.")
        try: doc_id = uuid.UUID(document_id)
        except ValueError: raise HTTPException(422, "document_id debe ser UUID.")
        with _runtime_connect(core, project) as conn:
            _set_runtime_context(conn, project_id, ctx)
            if ctx["kind"] == "service":
                deleted = conn.execute("DELETE FROM public.dragonbase_documents WHERE collection=%s AND document_id=%s RETURNING document_id", (collection, doc_id)).fetchone()
            else:
                deleted = conn.execute("DELETE FROM public.dragonbase_documents WHERE collection=%s AND document_id=%s AND owner_id=%s RETURNING document_id", (collection, doc_id, uuid.UUID(ctx["user_id"]))).fetchone()
        if not deleted: raise HTTPException(404, "Documento no encontrado.")
        return {"deleted": True, "id": str(doc_id)}

    @router.post("/api/v1/public/{project_id}/realtime/ticket")
    def realtime_ticket(project_id: str, api_key: str | None = Header(default=None, alias="X-DragonBase-API-Key"),
                        authorization: str | None = Header(default=None, alias="Authorization")):
        admin_project(project_id); ctx = _api_key_context(core, project_id, api_key, authorization); _require_scope(ctx, "realtime:connect")
        # Until row-level event filtering is available, only server-side service
        # keys may create a ticket. This prevents public clients from observing
        # event metadata for rows they are not authorized to read.
        if ctx["kind"] != "service":
            raise HTTPException(403, "Realtime de esta alpha requiere una Service API Key en un entorno confiable; el filtrado de eventos por usuario se habilitará después.")
        jti = uuid.uuid4(); expires = datetime.now(timezone.utc) + timedelta(seconds=60)
        with core._connect() as conn:
            conn.execute("DELETE FROM control.realtime_tickets WHERE expires_at < NOW() - INTERVAL '1 day' OR used_at < NOW() - INTERVAL '1 day'")
            conn.execute("INSERT INTO control.realtime_tickets(jti,project_id,expires_at) VALUES (%s,%s,%s)", (jti, uuid.UUID(project_id), expires))
        ticket = security.issue_token({"jti": str(jti), "project_id": project_id, "role": ctx["user_role"]}, JWT_SECRET, 60)
        return {"ticket": ticket, "expires_in": 60, "websocket": f"/api/v1/public/{project_id}/realtime"}

    @router.websocket("/api/v1/public/{project_id}/realtime")
    async def realtime_socket(websocket: WebSocket, project_id: str, ticket: str = Query(...)):
        await websocket.accept()
        try:
            claims = security.verify_token(ticket, JWT_SECRET, audience_project=project_id)
            jti = uuid.UUID(claims["jti"])
            if claims.get("token_type") == "platform_realtime":
                user_id = uuid.UUID(claims["sub"])
                session_id = uuid.UUID(claims["sid"])
                with core._connect() as conn:
                    consumed = conn.execute("""
                        UPDATE control.realtime_tickets t SET used_at=NOW()
                        WHERE t.jti=%s AND t.project_id=%s AND t.used_at IS NULL AND t.expires_at>NOW()
                          AND t.platform_user_id=%s AND t.platform_session_id=%s
                          AND EXISTS (
                              SELECT 1 FROM control.platform_sessions s
                              JOIN control.platform_users u ON u.id=s.user_id
                              JOIN control.projects p ON p.id=t.project_id
                              JOIN control.organization_memberships m ON m.organization_id=p.organization_id AND m.user_id=u.id
                              WHERE s.id=t.platform_session_id AND s.user_id=t.platform_user_id
                                AND s.revoked_at IS NULL AND s.expires_at>NOW() AND u.disabled=FALSE
                                AND u.email_verified_at IS NOT NULL AND m.role IN ('owner','admin','developer')
                          )
                        RETURNING t.jti
                    """, (jti, uuid.UUID(project_id), user_id, session_id)).fetchone()
            else:
                with core._connect() as conn:
                    consumed = conn.execute("UPDATE control.realtime_tickets SET used_at=NOW() WHERE jti=%s AND project_id=%s AND used_at IS NULL AND expires_at>NOW() AND platform_user_id IS NULL RETURNING jti", (jti, uuid.UUID(project_id))).fetchone()
            if not consumed:
                await websocket.close(code=4401, reason="Ticket inválido, vencido, revocado o ya usado"); return
            project = admin_project(project_id)
            def read_events(after_id: int):
                with core._project_db(project) as conn:
                    return conn.execute("SELECT id,schema_name,table_name,operation,row_id,created_at FROM dragonbase_internal.realtime_events WHERE project_id=%s AND id>%s ORDER BY id LIMIT 100", (uuid.UUID(project_id), after_id)).fetchall()
            with core._project_db(project) as conn:
                last_id = conn.execute("SELECT COALESCE(MAX(id),0) AS id FROM dragonbase_internal.realtime_events").fetchone()["id"]
            await websocket.send_json({"type": "ready", "project_id": project_id, "after_id": last_id})
            authorization_checks = 0
            while True:
                await asyncio.sleep(0.8)
                if claims.get("token_type") == "platform_realtime":
                    authorization_checks += 1
                    if authorization_checks >= 6:
                        authorization_checks = 0
                        still_authorized = await asyncio.to_thread(_platform_realtime_session_valid, core, project_id, claims)
                        if not still_authorized:
                            await websocket.close(code=4403, reason="Membresía o sesión revocada")
                            return
                events = await asyncio.to_thread(read_events, last_id)
                for event in events:
                    last_id = max(last_id, event["id"])
                    await websocket.send_json({"type": "database_change", **jsonable_encoder(event)})
        except WebSocketDisconnect:
            return
        except Exception:
            try: await websocket.close(code=1011, reason="Realtime error")
            except Exception: pass

    @router.get("/api/v1/projects/{project_id}/migrations", dependencies=[Depends(core._project_admin)])
    def list_migrations(project_id: str):
        admin_project(project_id)
        with core._connect() as conn:
            rows = conn.execute("SELECT version,migration_name AS name,checksum,status,applied_at,created_at FROM control.schema_migrations WHERE project_id=%s ORDER BY version", (uuid.UUID(project_id),)).fetchall()
        return jsonable_encoder({"items": rows})

    @router.post("/api/v1/projects/{project_id}/migrations", status_code=201, dependencies=[Depends(core._project_admin)])
    def create_migration(project_id: str, payload: MigrationCreate):
        admin_project(project_id)
        statements = [s for s in core.sqlparse.split(payload.sql) if s.strip()]
        normalized = [core.sqlparse.format(s, strip_comments=True) for s in statements]
        if not statements or any(core.BLOCKED_SQL.search(s) for s in normalized):
            raise HTTPException(403, "Migración vacía o contiene comandos bloqueados de administración del servidor.")
        checksum = hashlib.sha256(payload.sql.encode()).hexdigest()
        with core._connect() as conn:
            try:
                row = conn.execute("INSERT INTO control.schema_migrations(project_id,version,migration_name,checksum,sql_text,status) VALUES (%s,%s,%s,%s,%s,'pending') RETURNING id,version,migration_name AS name,checksum,status,created_at",
                                   (uuid.UUID(project_id), payload.version.strip(), payload.name.strip(), checksum, payload.sql)).fetchone()
            except psycopg.errors.UniqueViolation: raise HTTPException(409, "Ya existe esa versión de migración.")
        _audit(core, project_id, "admin-key", "migration.created", payload.version, {"checksum": checksum})
        return jsonable_encoder(row)

    @router.post("/api/v1/projects/{project_id}/migrations/{version}/apply", dependencies=[Depends(core._project_admin)])
    def apply_migration(project_id: str, version: str):
        project = admin_project(project_id)
        with core._connect() as conn:
            migration = conn.execute("SELECT * FROM control.schema_migrations WHERE project_id=%s AND version=%s", (uuid.UUID(project_id), version)).fetchone()
        if not migration: raise HTTPException(404, "Migración no encontrada.")
        if migration["status"] == "applied": return {"applied": True, "already_applied": True}
        if hashlib.sha256(migration["sql_text"].encode()).hexdigest() != migration["checksum"]: raise HTTPException(409, "El checksum de la migración cambió.")
        statements = [s for s in core.sqlparse.split(migration["sql_text"]) if s.strip()]
        try:
            with core._project_db(project) as conn:
                with conn.transaction():
                    conn.execute("SELECT set_config('statement_timeout', %s, true)", (f"{core.SQL_TIMEOUT_MS}ms",))
                    for statement in statements:
                        normalized = core.sqlparse.format(statement, strip_comments=True)
                        if core.BLOCKED_SQL.search(normalized): raise HTTPException(403, "Migración contiene comando bloqueado.")
                        conn.execute(statement)
                    core._secure_project_tables(conn)
        except psycopg.Error as exc:
            raise HTTPException(400, f"Falló la migración: {exc.__class__.__name__}")
        with core._connect() as conn:
            conn.execute("UPDATE control.schema_migrations SET status='applied',applied_at=NOW(),execution_ms=COALESCE(execution_ms,0) WHERE id=%s", (migration["id"],))
        _ensure_project_surface(core, project)
        _audit(core, project_id, "admin-key", "migration.applied", version)
        return {"applied": True, "version": version, "statements": len(statements)}

    @router.get("/api/v1/projects/{project_id}/schedules", dependencies=[Depends(core._project_admin)])
    def list_schedules(project_id: str):
        admin_project(project_id)
        with core._connect() as conn:
            rows = conn.execute("""
                SELECT id,name,event_name,interval_seconds,payload,enabled,next_run_at,last_run_at,created_by,created_at
                FROM control.scheduled_jobs WHERE project_id=%s ORDER BY created_at DESC
            """, (uuid.UUID(project_id),)).fetchall()
        return jsonable_encoder({"items": rows})

    @router.post("/api/v1/projects/{project_id}/schedules", status_code=201, dependencies=[Depends(core._project_admin)])
    def create_schedule(project_id: str, payload: ScheduleCreate,
                        authorization: str | None = Header(default=None, alias="Authorization")):
        admin_project(project_id)
        actor = "local-admin"
        if authorization:
            from app.tenancy import platform_context
            actor = platform_context(core, authorization)["email"]
        job_id = uuid.uuid4()
        with core._connect() as conn:
            try:
                row = conn.execute("""
                    INSERT INTO control.scheduled_jobs(id,project_id,name,event_name,interval_seconds,payload,next_run_at,created_by)
                    VALUES (%s,%s,%s,%s,%s,%s,NOW()+(%s * INTERVAL '1 second'),%s)
                    RETURNING id,name,event_name,interval_seconds,payload,enabled,next_run_at,created_at
                """, (job_id,uuid.UUID(project_id),payload.name.strip(),payload.event,payload.interval_seconds,Jsonb(payload.payload),payload.interval_seconds,actor)).fetchone()
            except psycopg.errors.UniqueViolation:
                raise HTTPException(409, "Ya existe una tarea programada con ese nombre en este proyecto.")
        _audit(core, project_id, actor, "schedule.created", payload.name, {"event": payload.event, "interval_seconds": payload.interval_seconds})
        return jsonable_encoder(row)

    @router.delete("/api/v1/projects/{project_id}/schedules/{schedule_id}", dependencies=[Depends(core._project_admin)])
    def delete_schedule(project_id: str, schedule_id: str):
        admin_project(project_id)
        try:
            parsed = uuid.UUID(schedule_id)
        except ValueError:
            raise HTTPException(404, "Tarea programada no encontrada.")
        with core._connect() as conn:
            row = conn.execute("DELETE FROM control.scheduled_jobs WHERE id=%s AND project_id=%s RETURNING name", (parsed,uuid.UUID(project_id))).fetchone()
        if not row:
            raise HTTPException(404, "Tarea programada no encontrada.")
        _audit(core, project_id, "admin-key", "schedule.deleted", row["name"], {})
        return {"deleted": True, "id": schedule_id}

    @router.get("/api/v1/projects/{project_id}/audit", dependencies=[Depends(core._project_admin)])
    def list_audit(project_id: str, limit: int = Query(100, ge=1, le=500)):
        admin_project(project_id)
        with core._connect() as conn:
            rows = conn.execute("SELECT id,actor_type,actor_id,action,resource_type,resource_id,metadata,created_at FROM control.audit_logs WHERE project_id=%s ORDER BY id DESC LIMIT %s", (uuid.UUID(project_id), limit)).fetchall()
        return jsonable_encoder({"items": rows})

    @router.get("/api/v1/projects/{project_id}/functions", dependencies=[Depends(core._project_admin)])
    def list_project_functions(project_id: str):
        """Read-only catalog of SQL functions and procedures in the selected project."""
        project = admin_project(project_id)
        with core._project_db(project) as conn:
            rows = conn.execute("""
                SELECT n.nspname AS schema,
                       p.proname AS name,
                       CASE p.prokind WHEN 'p' THEN 'PROCEDURE' ELSE 'FUNCTION' END AS kind,
                       pg_get_function_identity_arguments(p.oid) AS arguments,
                       pg_get_function_result(p.oid) AS result_type,
                       l.lanname AS language,
                       p.prosecdef AS security_definer,
                       p.provolatile AS volatility,
                       pg_get_userbyid(p.proowner) AS owner,
                       COALESCE(obj_description(p.oid, 'pg_proc'), '') AS description
                FROM pg_proc p
                JOIN pg_namespace n ON n.oid = p.pronamespace
                JOIN pg_language l ON l.oid = p.prolang
                WHERE n.nspname NOT IN ('pg_catalog', 'information_schema', 'dragonbase_internal')
                  AND n.nspname NOT LIKE 'pg_%'
                ORDER BY n.nspname, p.proname, arguments
                LIMIT 500
            """).fetchall()
        return jsonable_encoder({"items": rows, "read_only_catalog": True, "limit": 500})

    @router.get("/api/v1/projects/{project_id}/extensions", dependencies=[Depends(core._project_admin)])
    def list_project_extensions(project_id: str):
        """List extensions already installed in this project database; does not install them."""
        project = admin_project(project_id)
        with core._project_db(project) as conn:
            rows = conn.execute("""
                SELECT e.extname AS name, e.extversion AS version, n.nspname AS schema
                FROM pg_extension e
                JOIN pg_namespace n ON n.oid = e.extnamespace
                ORDER BY e.extname
            """).fetchall()
        return jsonable_encoder({"items": rows, "install_enabled": False})

    @router.get("/api/v1/projects/{project_id}/metrics", dependencies=[Depends(core._project_admin)])
    def project_metrics(project_id: str):
        project = admin_project(project_id)
        with core._project_db(project) as conn:
            size = conn.execute("SELECT pg_database_size(current_database()) AS bytes,pg_size_pretty(pg_database_size(current_database())) AS pretty").fetchone()
            tables = conn.execute("SELECT COUNT(*) AS count FROM information_schema.tables WHERE table_schema NOT IN ('information_schema','dragonbase_internal') AND table_schema NOT LIKE 'pg_%' AND table_type='BASE TABLE'").fetchone()
            stats = conn.execute("SELECT COALESCE(SUM(n_live_tup),0) AS estimated_rows,COALESCE(SUM(n_tup_ins),0) AS inserted,COALESCE(SUM(n_tup_upd),0) AS updated,COALESCE(SUM(n_tup_del),0) AS deleted FROM pg_stat_user_tables").fetchone()
            table_stats = conn.execute("""
                SELECT schemaname AS schema, relname AS table,
                       COALESCE(n_live_tup, 0) AS estimated_rows,
                       COALESCE(n_tup_ins, 0) AS inserted,
                       COALESCE(n_tup_upd, 0) AS updated,
                       COALESCE(n_tup_del, 0) AS deleted,
                       pg_total_relation_size(format('%I.%I', schemaname, relname)::regclass) AS size_bytes,
                       pg_size_pretty(pg_total_relation_size(format('%I.%I', schemaname, relname)::regclass)) AS size_pretty
                FROM pg_stat_user_tables
                ORDER BY size_bytes DESC, schemaname, relname
                LIMIT 50
            """).fetchall()
        return jsonable_encoder({"database": project["database_name"], **size, **tables, **stats, "table_stats": table_stats})

    @router.get("/api/v1/operations/backups", dependencies=[Depends(core._admin)])
    def list_backups():
        BACKUP_ROOT.mkdir(parents=True, exist_ok=True)
        items = []
        for path in sorted(BACKUP_ROOT.glob("*"), key=lambda p: p.stat().st_mtime, reverse=True):
            if path.is_file() and path.suffix.lower() in {".sql", ".dump", ".backup"}:
                stat = path.stat(); items.append({"name": path.name, "size_bytes": stat.st_size, "modified_at": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()})
        return {"items": items, "path": str(BACKUP_ROOT), "create_command": "Ejecuta RESPALDAR_DRAGONBASE.bat en Windows."}

    @router.get("/api/v1/projects/{project_id}/webhooks", dependencies=[Depends(core._project_admin)])
    def list_webhooks(project_id: str):
        admin_project(project_id)
        with core._connect() as conn:
            rows = conn.execute("""
                SELECT w.id,w.name,w.url,w.event,w.enabled,w.created_at,
                       COUNT(d.id) FILTER (WHERE d.status='pending') AS pending_deliveries,
                       COUNT(d.id) FILTER (WHERE d.status='dead') AS dead_deliveries
                FROM control.webhooks w LEFT JOIN control.webhook_deliveries d ON d.webhook_id=w.id
                WHERE w.project_id=%s GROUP BY w.id ORDER BY w.created_at DESC
            """, (uuid.UUID(project_id),)).fetchall()
        return jsonable_encoder({"items": rows, "delivery_runtime": "enabled_with_retries"})

    @router.post("/api/v1/projects/{project_id}/webhooks", status_code=201, dependencies=[Depends(core._project_admin)])
    def create_webhook(project_id: str, payload: WebhookCreate):
        admin_project(project_id)
        from app.tenancy import encrypt_webhook_secret
        from app.webhook_worker import _validate_public_https_url
        try:
            _validate_public_https_url(payload.url)
        except ValueError as exc:
            raise HTTPException(422, "El webhook debe apuntar a un host HTTPS público, sin redirecciones privadas ni puertos alternativos.") from exc
        secret = secrets.token_urlsafe(36)
        webhook_id = uuid.uuid4()
        with core._connect() as conn:
            try:
                row = conn.execute("""
                    INSERT INTO control.webhooks(id,project_id,name,url,event,enabled,signing_secret_enc)
                    VALUES (%s,%s,%s,%s,%s,%s,%s)
                    RETURNING id,name,url,event,enabled,created_at
                """, (webhook_id,uuid.UUID(project_id),payload.name.strip(),payload.url,payload.event,payload.enabled,encrypt_webhook_secret(secret))).fetchone()
            except psycopg.errors.UniqueViolation:
                raise HTTPException(409, "Ya existe un webhook con ese nombre.")
        _audit(core, project_id, "admin-key", "webhook.registered", payload.name, {"event": payload.event})
        # The secret is returned once. It is stored encrypted and never listed again.
        return jsonable_encoder({**row, "signing_secret": secret, "delivery_runtime": "enabled_with_retries"})

    @router.post("/api/v1/projects/{project_id}/webhooks/{webhook_id}/rotate-secret", dependencies=[Depends(core._project_admin)])
    def rotate_webhook_secret(project_id: str, webhook_id: str):
        admin_project(project_id)
        from app.tenancy import encrypt_webhook_secret
        try:
            parsed_id = uuid.UUID(webhook_id)
        except ValueError:
            raise HTTPException(404, "Webhook no encontrado.")
        secret = secrets.token_urlsafe(36)
        with core._connect() as conn:
            row = conn.execute("""
                UPDATE control.webhooks SET signing_secret_enc=%s,enabled=TRUE
                WHERE id=%s AND project_id=%s
                RETURNING name,event
            """, (encrypt_webhook_secret(secret), parsed_id, uuid.UUID(project_id))).fetchone()
        if not row:
            raise HTTPException(404, "Webhook no encontrado.")
        _audit(core, project_id, "admin-key", "webhook.secret_rotated", row["name"], {"event": row["event"]})
        return {"rotated": True, "signing_secret": secret, "warning": "Guarda este secreto ahora; no volverá a mostrarse."}

    @router.get("/api/v1/projects/{project_id}/webhooks/{webhook_id}/deliveries", dependencies=[Depends(core._project_admin)])
    def list_webhook_deliveries(project_id: str, webhook_id: str, limit: int = Query(50, ge=1, le=200)):
        admin_project(project_id)
        try:
            parsed_id = uuid.UUID(webhook_id)
        except ValueError:
            raise HTTPException(404, "Webhook no encontrado.")
        with core._connect() as conn:
            rows = conn.execute("""
                SELECT id,event_name,status,attempts,next_attempt_at,last_status_code,last_error,created_at,delivered_at
                FROM control.webhook_deliveries WHERE project_id=%s AND webhook_id=%s
                ORDER BY created_at DESC LIMIT %s
            """, (uuid.UUID(project_id), parsed_id, limit)).fetchall()
        return jsonable_encoder({"items": rows})

    @router.delete("/api/v1/projects/{project_id}/webhooks/{webhook_id}", dependencies=[Depends(core._project_admin)])
    def delete_webhook(project_id: str, webhook_id: str):
        admin_project(project_id)
        with core._connect() as conn:
            row = conn.execute("DELETE FROM control.webhooks WHERE id=%s AND project_id=%s RETURNING id", (uuid.UUID(webhook_id),uuid.UUID(project_id))).fetchone()
        if not row: raise HTTPException(404, "Webhook no encontrado.")
        return {"deleted": True}

    return router

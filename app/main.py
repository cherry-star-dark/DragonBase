from __future__ import annotations

import asyncio
import hmac
import json
import hashlib
import os
import re
import shutil
import time
import uuid
import secrets
import smtplib
import ssl
from email.message import EmailMessage
from contextlib import asynccontextmanager
from io import BytesIO
from datetime import date, datetime, time as dt_time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

import psycopg
import sqlparse
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from psycopg.types.json import Json, Jsonb
from pydantic import BaseModel, ConfigDict, Field, EmailStr
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from app.reporting import build_report_pdf
from fastapi.encoders import jsonable_encoder


# Load DragonBase's private local configuration before any os.getenv() constants.
def _load_dragonbase_env_file() -> None:
    local_app_data = os.getenv("LOCALAPPDATA")
    candidates = ([Path(local_app_data) / "DragonBase" / ".env"] if local_app_data else [])
    candidates.append(Path.home() / ".config" / "DragonBase" / ".env")
    for env_path in candidates:
        if not env_path.is_file():
            continue
        for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[7:].lstrip()
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            key, value = key.strip(), value.strip()
            if not key or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
                continue
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("\"", "'"):
                value = value[1:-1]
            else:
                value = value.split(" #", 1)[0].rstrip()
            # Keep explicitly supplied process variables above the file values.
            os.environ.setdefault(key, value)
        break


_load_dragonbase_env_file()

APP_VERSION = "0.10.0-native-pg19-studio"
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://dragonbase_app:CONFIGURAR_PASSWORD@127.0.0.1:5432/dragonbase_control",
)
PROVISIONER_DATABASE_URL = os.getenv("DRAGONBASE_PROVISIONER_URL", "")
CONTROL_SCHEMA = os.getenv("DRAGONBASE_CONTROL_SCHEMA", "control")
ADMIN_KEY = os.getenv("DRAGONBASE_ADMIN_KEY", "")
SQL_TIMEOUT_MS = max(1000, min(int(os.getenv("DRAGONBASE_SQL_TIMEOUT_MS", "15000")), 60000))
MAX_ROWS = max(50, min(int(os.getenv("DRAGONBASE_MAX_ROWS", "500")), 2000))
FRONTEND_FILE = Path(os.getenv("FRONTEND_FILE", str(Path(__file__).parent.parent / "frontend" / "DragonBase.html")))
BRIDGE_FILE = FRONTEND_FILE.parent / "dragonbase-bridge.js"
MODULES_FILE = FRONTEND_FILE.parent / "dragonbase-modules.js"
APP_ROOT = Path(__file__).resolve().parent.parent
BRAND_LOGO_FILE = APP_ROOT / "branding" / "dragonbase-logo.png"
BRAND_EMBLEM_FILE = APP_ROOT / "branding" / "dragonbase-emblem.png"
REPORT_MASTER_KEY_HEX = os.getenv("DRAGONBASE_REPORT_MASTER_KEY", "")
REPORT_PUBLIC_URL = os.getenv("DRAGONBASE_PUBLIC_URL", "http://127.0.0.1:8765").rstrip("/")

IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
SLUG_RE = re.compile(r"[^a-z0-9]+")
ALLOWED_TYPES = {
    "text": "TEXT",
    "varchar": "VARCHAR(255)",
    "integer": "INTEGER",
    "bigint": "BIGINT",
    "smallint": "SMALLINT",
    "boolean": "BOOLEAN",
    "uuid": "UUID",
    "json": "JSON",
    "jsonb": "JSONB",
    "date": "DATE",
    "timestamp": "TIMESTAMP",
    "timestamptz": "TIMESTAMPTZ",
    "numeric": "NUMERIC(18,4)",
    "real": "REAL",
    "double precision": "DOUBLE PRECISION",
}
BLOCKED_SQL = re.compile(
    # SQL Studio is project-scoped; server/cluster administration stays unavailable.
    r"\b(CREATE|DROP|ALTER)\s+(DATABASE|ROLE|USER|SUBSCRIPTION|TABLESPACE)\b"
    r"|\b(DROP|ALTER)\s+(SCHEMA|EXTENSION)\b|\bCREATE\s+EXTENSION\b"
    r"|\bALTER\s+SYSTEM\b|\b(GRANT|REVOKE|COPY|VACUUM|REINDEX|CLUSTER)\b"
    r"|\b(SET\s+ROLE|RESET\s+ROLE|DISCARD\s+ALL)\b"
    r"|^\s*(SET|RESET|BEGIN|COMMIT|ROLLBACK|SAVEPOINT|END)\b"
    r"|\bSET\s+(statement_timeout|lock_timeout|search_path|session_authorization)\b"
    r"|\bset_config\s*\("
    r"|\b(DROP\s+OWNED|REASSIGN\s+OWNED)\b"
    r"|\b(DISABLE|NO\s+FORCE)\s+ROW\s+LEVEL\s+SECURITY\b"
    r"|\bOWNER\s+TO\b"
    r"|\b(DO|CALL)\s+"
    r"|\bCREATE\s+(OR\s+REPLACE\s+)?(FUNCTION|PROCEDURE|EVENT\s+TRIGGER)\b"
    r"|\bpg_(read_file|read_binary_file|ls_dir|write_file|terminate_backend|cancel_backend|reload_conf|create_restore_point|switch_wal|start_backup|stop_backup)\s*\("
    r"|\b(lo_import|lo_export|dblink|dblink_exec)\s*\(",
    re.IGNORECASE,
)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectCreate(StrictModel):
    name: str = Field(min_length=2, max_length=60)


class ColumnCreate(StrictModel):
    name: str = Field(min_length=1, max_length=63)
    type: str = "text"
    nullable: bool = True
    primary: bool = False
    unique: bool = False


class TableCreate(StrictModel):
    name: str = Field(min_length=1, max_length=63)
    schema: str = "public"
    columns: list[ColumnCreate] = Field(default_factory=list, max_length=30)


class RowCreate(StrictModel):
    values: dict[str, Any]


class RowUpdate(StrictModel):
    values: dict[str, Any]


class SQLExecute(StrictModel):
    query: str = Field(min_length=1, max_length=50000)


class ReportCreate(StrictModel):
    organization: str = Field(default="", max_length=120)
    report_title: str = Field(min_length=3, max_length=140)
    period_label: str = Field(default="Periodo no especificado", max_length=100)
    recipient: str = Field(default="Administrador DragonBase", min_length=2, max_length=120)
    classification: str = Field(default="CONFIDENCIAL", pattern=r"^(CONFIDENCIAL|INTERNO|PUBLICO)$")
    schema_name: str = Field(default="public", min_length=1, max_length=63)
    table_name: str = Field(min_length=1, max_length=63)
    columns: list[str] = Field(default_factory=list, max_length=40)
    summary: str = Field(default="", max_length=3000)
    date_column: str | None = Field(default=None, max_length=63)
    date_from: date | None = None
    date_to: date | None = None
    max_rows: int = Field(default=500, ge=1, le=1000)


class SecureReportCreate(ReportCreate):
    owner_name: str = Field(min_length=2, max_length=120)
    owner_email: EmailStr
    recipient_email: EmailStr
    access_hours: Literal[24, 48] = 24


class ReportOwnerVerify(StrictModel):
    verification_code: str = Field(pattern=r"^[0-9]{6}$")


class ReportAccessRedeem(StrictModel):
    access_code: str = Field(min_length=32, max_length=128)


def _connect(dbname: str | None = None) -> psycopg.Connection:
    """Connect with the least-privileged DragonBase application role."""
    opts = conninfo_to_dict(DATABASE_URL)
    if dbname:
        opts["dbname"] = dbname
    return psycopg.connect(**opts, row_factory=dict_row, connect_timeout=8)


def _provisioner_connect(dbname: str | None = None) -> psycopg.Connection:
    """Connect with the isolated CREATEDB/CREATEROLE provisioning role."""
    if not PROVISIONER_DATABASE_URL:
        raise RuntimeError(
            "Falta DRAGONBASE_PROVISIONER_URL. Configura dragonbase_provisioner "
            "para crear y eliminar bases de proyectos de forma controlada."
        )
    opts = conninfo_to_dict(PROVISIONER_DATABASE_URL)
    if dbname:
        opts["dbname"] = dbname
    return psycopg.connect(**opts, row_factory=dict_row, connect_timeout=8)


def _admin(request_key: str | None = Header(default=None, alias="X-DragonBase-Key")) -> None:
    if not ADMIN_KEY:
        raise HTTPException(503, "DRAGONBASE_ADMIN_KEY no está configurada. Ejecuta el instalador local.")
    if not request_key or not hmac.compare_digest(request_key, ADMIN_KEY):
        raise HTTPException(401, "Clave de administración incorrecta.")


def _project_admin(
    request: Request,
    request_key: str | None = Header(default=None, alias="X-DragonBase-Key"),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> None:
    """Local owner key OR an authenticated organization project manager.

    Global engine/project-list/destructive cluster routes remain protected by
    _admin. This dependency is only for a project_id-scoped operation.
    """
    if ADMIN_KEY and request_key and hmac.compare_digest(request_key, ADMIN_KEY):
        return
    project_id = request.path_params.get("project_id")
    if not project_id:
        raise HTTPException(401, "Se requiere una sesión de administrador.")
    from app.tenancy import authorize_project_admin
    authorize_project_admin(__import__(__name__, fromlist=["*"]), str(project_id), authorization)


def _valid_identifier(value: str, what: str = "identificador") -> str:
    if not IDENTIFIER_RE.fullmatch(value):
        raise HTTPException(422, f"Nombre de {what} no válido. Usa letras, números y guion bajo; máximo 63 caracteres.")
    return value


def _slug(value: str) -> str:
    value = SLUG_RE.sub("-", value.strip().lower()).strip("-")
    return (value[:42] or "proyecto")


def _project(project_id: str) -> dict[str, Any]:
    try:
        parsed = uuid.UUID(project_id)
    except (ValueError, TypeError):
        raise HTTPException(404, "Proyecto no encontrado.")
    with _connect() as conn:
        row = conn.execute(
            "SELECT id, name, slug, database_name, created_at FROM control.projects WHERE id = %s",
            (parsed,),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Proyecto no encontrado.")
    return row


def _project_db(project: dict[str, Any]) -> psycopg.Connection:
    """Open a project connection for trusted Studio/admin operations.

    The connection remains the limited dragonbase_app login. RLS is satisfied
    through a transaction/session context set only inside this protected API.
    Public client traffic uses the separate derived runtime role instead.
    """
    try:
        conn = _connect(project["database_name"])
        conn.execute("SELECT set_config('dragonbase.api_role', 'service_role', false)")
        conn.execute("SELECT set_config('dragonbase.project_id', %s, false)", (str(project["id"]),))
        return conn
    except psycopg.Error as exc:
        raise HTTPException(503, f"No se pudo abrir la base del proyecto: {exc.__class__.__name__}")


def _create_database(database_name: str) -> None:
    """Create a project DB through the dedicated provisioner, then grant app access."""
    app_user = conninfo_to_dict(DATABASE_URL).get("user", "dragonbase_app")
    with _provisioner_connect("postgres") as conn:
        conn.autocommit = True
        found = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (database_name,)).fetchone()
        if not found:
            conn.execute(
                sql.SQL("CREATE DATABASE {} ENCODING 'UTF8' TEMPLATE template0").format(
                    sql.Identifier(database_name)
                )
            )
    with _provisioner_connect(database_name) as conn:
        conn.execute(sql.SQL("GRANT CONNECT, CREATE ON DATABASE {} TO {}").format(
            sql.Identifier(database_name), sql.Identifier(app_user)
        ))
        conn.execute(sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(sql.Identifier(app_user)))


def _seed_project_database(database_name: str) -> None:
    with _connect(database_name) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS public.usuarios (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                correo TEXT NOT NULL UNIQUE,
                nombre TEXT NOT NULL,
                rol TEXT NOT NULL DEFAULT 'usuario',
                activo BOOLEAN NOT NULL DEFAULT TRUE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS public.videojuegos (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                titulo VARCHAR(180) NOT NULL,
                categoria VARCHAR(80),
                plataforma VARCHAR(80),
                edad_minima INTEGER NOT NULL DEFAULT 0,
                publicado BOOLEAN NOT NULL DEFAULT FALSE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS public.publicaciones (
                id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
                usuario_id BIGINT REFERENCES public.usuarios(id) ON DELETE SET NULL,
                contenido TEXT NOT NULL,
                estado VARCHAR(24) NOT NULL DEFAULT 'publicada',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
        """)
        conn.execute("""
            INSERT INTO public.usuarios (id, correo, nombre, rol, activo) VALUES
            (1, 'admin@dragonbase.local', 'Administrador de DragonBase', 'admin', TRUE),
            (2, 'demo@dragonbase.local', 'Usuario de demostración', 'usuario', TRUE)
            ON CONFLICT (id) DO NOTHING
        """)
        conn.execute("""
            INSERT INTO public.videojuegos (id, titulo, categoria, plataforma, edad_minima, publicado) VALUES
            (1, 'Pixel Quest', 'Plataformas', 'PC', 7, TRUE),
            (2, 'Nebula Run', 'Aventura', 'Web', 12, TRUE),
            (3, 'Dragon Arena', 'Acción', 'PC', 16, FALSE)
            ON CONFLICT (id) DO NOTHING
        """)
        conn.execute("""
            INSERT INTO public.publicaciones (id, usuario_id, contenido, estado) VALUES
            (1, 2, 'DragonBase ya tiene una base de datos PostgreSQL real.', 'publicada')
            ON CONFLICT (id) DO NOTHING
        """)
        conn.execute("SELECT setval(pg_get_serial_sequence('public.usuarios','id'), GREATEST((SELECT COALESCE(MAX(id), 1) FROM public.usuarios), 1), true)")
        conn.execute("SELECT setval(pg_get_serial_sequence('public.videojuegos','id'), GREATEST((SELECT COALESCE(MAX(id), 1) FROM public.videojuegos), 1), true)")
        conn.execute("SELECT setval(pg_get_serial_sequence('public.publicaciones','id'), GREATEST((SELECT COALESCE(MAX(id), 1) FROM public.publicaciones), 1), true)")


def _initialize() -> None:
    """Validate native PostgreSQL 19 and both least-privilege service accounts."""
    try:
        with _connect() as conn:
            row = conn.execute("""
                SELECT current_database() AS database_name,
                       current_user AS user_name,
                       current_setting('server_version') AS server_version,
                       to_regclass('control.projects') AS projects_table,
                       r.rolsuper, r.rolcreatedb, r.rolcreaterole, r.rolinherit, r.rolbypassrls
                FROM pg_roles r WHERE r.rolname = current_user
            """).fetchone()
            expected_user = conninfo_to_dict(DATABASE_URL).get("user", "dragonbase_app")
            if row["user_name"] != expected_user:
                raise RuntimeError(
                    f"DATABASE_URL debe conectar como {expected_user}; se conectó como {row['user_name']}."
                )
            if (row["rolsuper"] or row["rolcreatedb"] or row["rolcreaterole"]
                    or row["rolinherit"] or row["rolbypassrls"]):
                raise RuntimeError(
                    "dragonbase_app debe ser NO SUPERUSER, NOCREATEDB, NOCREATEROLE, "
                    "NOINHERIT y NOBYPASSRLS. Ejecuta la migración de control como postgres."
                )
            if row["projects_table"] is None:
                raise RuntimeError(
                    "No existe control.projects. Ejecuta database/migrations/001_native_control_plane.sql "
                    "en dragonbase_control como postgres antes de iniciar DragonBase."
                )
            required = ("project_api_keys", "project_settings", "schema_migrations", "audit_logs")
            missing = [name for name in required if conn.execute(
                "SELECT to_regclass(%s) AS object_name", (f"control.{name}",)
            ).fetchone()["object_name"] is None]
            if missing:
                raise RuntimeError(
                    "Faltan tablas del plano de control: " + ", ".join(missing) +
                    ". Ejecuta database/migrations/001_native_control_plane.sql."
                )
            if not str(row["server_version"]).startswith("19"):
                raise RuntimeError(
                    f"DragonBase está configurado para PostgreSQL 19; servidor detectado: {row['server_version']}."
                )
        if not PROVISIONER_DATABASE_URL:
            raise RuntimeError(
                "Falta DRAGONBASE_PROVISIONER_URL. Ejecuta database/002_prepare_provisioner.sql "
                "como postgres y configura la contraseña del provisioner."
            )
        with _provisioner_connect("postgres") as conn:
            provisioner = conn.execute("""
                SELECT r.rolname, r.rolsuper, r.rolcreatedb, r.rolcreaterole, r.rolinherit,
                       r.rolbypassrls, r.rolreplication
                FROM pg_roles r WHERE r.rolname = current_user
            """).fetchone()
            if (not provisioner or provisioner["rolsuper"] or not provisioner["rolcreatedb"]
                    or not provisioner["rolcreaterole"] or provisioner["rolinherit"]
                    or provisioner["rolbypassrls"] or provisioner["rolreplication"]):
                raise RuntimeError(
                    "dragonbase_provisioner debe tener CREATEDB y CREATEROLE, NOINHERIT, NOBYPASSRLS, NOREPLICATION y no SUPERUSER."
                )
    except Exception as exc:
        if isinstance(exc, RuntimeError):
            raise
        raise RuntimeError(
            "No se pudo validar PostgreSQL 19 nativo. Comprueba DATABASE_URL, DRAGONBASE_PROVISIONER_URL, "
            f"las contraseñas y que el servicio postgresql-x64-19 esté activo ({exc.__class__.__name__})."
        ) from exc


@asynccontextmanager
async def lifespan(_: FastAPI):
    if os.getenv("DRAGONBASE_ENV", "local").strip().lower() == "production":
        cors_value = os.getenv("DRAGONBASE_CORS_ORIGINS", "").strip()
        if not cors_value or cors_value == "*":
            raise RuntimeError("Producción requiere DRAGONBASE_CORS_ORIGINS explícitos; no se permite '*'.")
        if not REPORT_PUBLIC_URL.startswith("https://"):
            raise RuntimeError("Producción pública requiere DRAGONBASE_PUBLIC_URL con HTTPS.")
        if not ADMIN_KEY or len(ADMIN_KEY) < 32:
            raise RuntimeError("Producción requiere DRAGONBASE_ADMIN_KEY fuerte para operaciones globales.")
    _initialize()
    from app.extended import initialize_extensions
    initialize_extensions(__import__(__name__, fromlist=["*"]))
    try:
        _purge_expired_secure_reports()
    except Exception as exc:
        print(f"DragonBase report-vault maintenance deferred: {exc.__class__.__name__}")
    # Recover deliveries that were being processed when a worker stopped uncleanly.
    with _connect() as conn:
        conn.execute("""
            UPDATE control.webhook_deliveries SET status='pending',processing_at=NULL,next_attempt_at=NOW()
            WHERE status='processing' AND processing_at < NOW()-INTERVAL '5 minutes'
        """)
    from app.webhook_worker import run_worker
    webhook_task = asyncio.create_task(run_worker(__import__(__name__, fromlist=["*"])))
    try:
        yield
    finally:
        webhook_task.cancel()
        try:
            await webhook_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="DragonBase Engine",
    version=APP_VERSION,
    description="Motor DragonBase con PostgreSQL, administración de proyectos, SQL Studio, servicios de plataforma e informes PDF protegidos.",
    lifespan=lifespan,
)

_cors_raw = os.getenv("DRAGONBASE_CORS_ORIGINS", "http://127.0.0.1:8765,http://localhost:8765").strip()
_cors_origins = ["*"] if _cors_raw == "*" else [origin.strip() for origin in _cors_raw.split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins or ["http://127.0.0.1:8765", "http://localhost:8765"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-DragonBase-Key", "X-DragonBase-API-Key"],
    expose_headers=["Content-Disposition", "X-DragonBase-Report-ID", "X-DragonBase-Report-SHA256"],
    max_age=600,
)


_allowed_hosts_raw = os.getenv("DRAGONBASE_ALLOWED_HOSTS", "127.0.0.1,localhost,testserver").strip()
_allowed_hosts = [h.strip() for h in _allowed_hosts_raw.split(",") if h.strip()]
if _allowed_hosts and "*" not in _allowed_hosts:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=_allowed_hosts)


@app.middleware("http")
async def dragonbase_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.url.path.startswith("/api/") or request.url.path in {"/", "/platform", "/report-access"}:
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.get("/", include_in_schema=False)
def home():
    if not FRONTEND_FILE.is_file():
        raise HTTPException(404, "No se encontró DragonBase.html")
    return FileResponse(FRONTEND_FILE, headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"})


@app.get("/dragonbase-bridge.js", include_in_schema=False)
def bridge_script():
    if not BRIDGE_FILE.is_file():
        raise HTTPException(404, "No se encontró el puente de DragonBase Studio")
    return FileResponse(BRIDGE_FILE, media_type="application/javascript", headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"})


@app.get("/dragonbase-modules.js", include_in_schema=False)
def modules_script():
    if not MODULES_FILE.is_file():
        raise HTTPException(404, "No se encontró el módulo de servicios de DragonBase Studio")
    return FileResponse(MODULES_FILE, media_type="application/javascript", headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"})


@app.get("/dragonbase-logo.png", include_in_schema=False)
def brand_logo():
    if not BRAND_LOGO_FILE.is_file():
        raise HTTPException(404, "No se encontró el logotipo DragonBase")
    return FileResponse(BRAND_LOGO_FILE, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/dragonbase-emblem.png", include_in_schema=False)
def brand_emblem():
    if not BRAND_EMBLEM_FILE.is_file():
        raise HTTPException(404, "No se encontró el emblema DragonBase")
    return FileResponse(BRAND_EMBLEM_FILE, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/platform", response_class=HTMLResponse, include_in_schema=False)
def platform_portal():
    from app.tenancy import platform_html_file
    return platform_html_file(__import__(__name__, fromlist=["*"]))


@app.get("/api/v1/health")
def health():
    try:
        with _connect() as conn:
            version = conn.execute("SELECT current_setting('server_version') AS version").fetchone()["version"]
            dbname = conn.execute("SELECT current_database() AS name").fetchone()["name"]
        return {"status": "online", "service": "DragonBase Engine", "version": APP_VERSION, "postgresql": version, "control_database": dbname}
    except Exception as exc:
        raise HTTPException(503, f"PostgreSQL 19 no disponible: {exc.__class__.__name__}")


@app.get("/api/v1/ready")
def readiness():
    required = ("platform_users", "platform_sessions", "organizations", "organization_memberships",
                "organization_invites", "platform_email_tokens", "rate_limit_buckets", "webhook_deliveries",
                "scheduled_jobs", "scheduled_job_runs")
    try:
        with _connect() as conn:
            version = int(conn.execute("SHOW server_version_num").fetchone()["server_version_num"])
            missing = [name for name in required if conn.execute(
                "SELECT to_regclass(%s) AS name", (f"control.{name}",)
            ).fetchone()["name"] is None]
        if version < 190000 or missing:
            raise HTTPException(503, "DragonBase aún no está listo: verifica PostgreSQL 19 y las migraciones 005.")
        return {"status": "ready", "postgresql_major": version // 10000, "multi_tenant": True}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(503, f"DragonBase no está listo ({exc.__class__.__name__}).")


@app.get("/api/v1/configuration/status", dependencies=[Depends(_admin)])
def configuration_status():
    """Return configuration readiness only; never disclose local secret values."""
    def present(name: str) -> bool:
        return bool(os.getenv(name, "").strip())

    try:
        report_key = bytes.fromhex(os.getenv("DRAGONBASE_REPORT_MASTER_KEY", "").strip())
        report_key_ready = len(report_key) == 32
    except ValueError:
        report_key_ready = False

    smtp_ready = all(present(name) for name in (
        "DRAGONBASE_SMTP_HOST",
        "DRAGONBASE_SMTP_USER",
        "DRAGONBASE_SMTP_PASSWORD",
        "DRAGONBASE_SMTP_FROM",
    ))
    items = [
        {"key": "DATABASE_URL", "label": "Conexión PostgreSQL de control", "configured": present("DATABASE_URL"), "required": True, "source": ".env local"},
        {"key": "DRAGONBASE_PROVISIONER_URL", "label": "Cuenta de aprovisionamiento", "configured": present("DRAGONBASE_PROVISIONER_URL"), "required": True, "source": ".env local"},
        {"key": "DRAGONBASE_ROLE_SECRET", "label": "Secreto de roles", "configured": present("DRAGONBASE_ROLE_SECRET"), "required": True, "source": ".env local"},
        {"key": "DRAGONBASE_JWT_SECRET", "label": "Firma de sesiones JWT", "configured": present("DRAGONBASE_JWT_SECRET"), "required": True, "source": ".env local"},
        {"key": "DRAGONBASE_API_KEY_PEPPER", "label": "Protección de API Keys", "configured": present("DRAGONBASE_API_KEY_PEPPER"), "required": True, "source": ".env local"},
        {"key": "DRAGONBASE_REPORT_MASTER_KEY", "label": "Cifrado de informes seguros", "configured": report_key_ready, "required": False, "source": ".env local"},
        {"key": "DRAGONBASE_SMTP", "label": "Correo SMTP", "configured": smtp_ready, "required": False, "source": ".env local"},
        {"key": "DRAGONBASE_PUBLIC_URL", "label": "URL de acceso a informes", "configured": present("DRAGONBASE_PUBLIC_URL"), "required": False, "source": ".env local"},
        {"key": "FRONTEND_FILE", "label": "Interfaz DragonBase Studio", "configured": FRONTEND_FILE.is_file(), "required": True, "source": "Archivo frontend"},
    ]
    return {
        "version": APP_VERSION,
        "items": items,
        "smtp_ready": smtp_ready,
        "secure_reports_ready": smtp_ready and report_key_ready,
        "frontend_ready": FRONTEND_FILE.is_file(),
        "secrets_exposed": False,
    }


@app.get("/api/v1/engine", dependencies=[Depends(_admin)])
def engine_info():
    with _connect() as conn:
        row = conn.execute("""
            SELECT current_setting('server_version') AS postgres_version,
                   current_database() AS control_database,
                   pg_postmaster_start_time() AS started_at,
                   pg_size_pretty(pg_database_size(current_database())) AS control_size
        """).fetchone()
        db_count = conn.execute("SELECT COUNT(*) AS count FROM pg_database WHERE datistemplate = FALSE").fetchone()["count"]
    return jsonable_encoder({"engine": "PostgreSQL", "status": "online", "database_count": db_count, **row})


@app.get("/api/v1/projects", dependencies=[Depends(_admin)])
def list_projects():
    with _connect() as conn:
        rows = conn.execute("SELECT id, name, slug, database_name, created_at FROM control.projects ORDER BY created_at").fetchall()
    return jsonable_encoder({"items": rows})


def _provision_project_resource(project_name: str, organization_id: str | None = None) -> dict[str, Any]:
    project_name = project_name.strip()
    if len(project_name) < 2:
        raise HTTPException(422, "El nombre del proyecto debe contener al menos dos caracteres no vacíos.")
    project_id = uuid.uuid4()
    slug_base = _slug(project_name)
    slug = f"{slug_base[:45]}-{project_id.hex[:8]}" if organization_id else slug_base
    db_name = f"db_{slug.replace('-', '_')[:28]}_{project_id.hex[:10]}"
    with _connect() as conn:
        exists = conn.execute("SELECT 1 FROM control.projects WHERE slug = %s", (slug,)).fetchone()
        if organization_id:
            org = conn.execute("SELECT id,status FROM control.organizations WHERE id=%s", (uuid.UUID(organization_id),)).fetchone()
            if not org or org["status"] != "active":
                raise HTTPException(404, "Organización no disponible.")
    if exists:
        raise HTTPException(409, "Ya existe un proyecto con un nombre equivalente.")
    database_created = False
    project_record = {"id": project_id, "name": project_name, "slug": slug, "database_name": db_name}
    try:
        _create_database(db_name)
        database_created = True
        _seed_project_database(db_name)
        from app.extended import _ensure_project_surface
        _ensure_project_surface(__import__(__name__, fromlist=["*"]), project_record)
        with _connect() as conn:
            conn.execute(
                "INSERT INTO control.projects (id, name, slug, database_name, organization_id) VALUES (%s, %s, %s, %s, %s)",
                (project_id, project_name, slug, db_name, uuid.UUID(organization_id) if organization_id else None),
            )
    except Exception as exc:
        if database_created:
            try:
                with _provisioner_connect("postgres") as provisioner:
                    provisioner.autocommit = True
                    provisioner.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(db_name)))
                    runtime_role, _ = __import__("app.security", fromlist=["derive_runtime_password"]).derive_runtime_password(
                        os.getenv("DRAGONBASE_ROLE_SECRET", ""), str(project_id)
                    )
                    provisioner.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(runtime_role)))
            except Exception:
                pass
        if isinstance(exc, HTTPException):
            raise
        if isinstance(exc, psycopg.Error):
            raise HTTPException(400, f"No se pudo crear el proyecto: {exc.__class__.__name__}") from exc
        raise HTTPException(500, f"No se pudo completar el aprovisionamiento del proyecto: {exc.__class__.__name__}") from exc
    return jsonable_encoder({"id": project_id, "name": project_name, "slug": slug, "database_name": db_name,
                             "organization_id": organization_id})


@app.post("/api/v1/projects", status_code=201, dependencies=[Depends(_admin)])
def create_project(payload: ProjectCreate):
    return _provision_project_resource(payload.name)


@app.delete("/api/v1/projects/{project_id}", dependencies=[Depends(_admin)])
def delete_project(project_id: str, confirm: str = Query(..., min_length=2, max_length=60)):
    """Delete a project after exact-name confirmation and clean its control metadata."""
    project = _project(project_id)
    if not hmac.compare_digest(confirm, project["name"]):
        raise HTTPException(409, "La confirmación debe coincidir exactamente con el nombre del proyecto.")
    try:
        from app.security import derive_runtime_password
        role_secret = os.getenv("DRAGONBASE_ROLE_SECRET", "")
        role_name = derive_runtime_password(role_secret, str(project["id"]))[0] if len(role_secret) >= 32 else None

        # The provisioner handles only cluster-level database/role cleanup.
        with _provisioner_connect("postgres") as provisioner:
            provisioner.autocommit = True
            provisioner.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                    sql.Identifier(project["database_name"])
                )
            )
            if role_name:
                provisioner.execute(
                    sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role_name))
                )

        # dragonbase_app has EXECUTE only on this narrowly scoped routine.
        # The routine removes dependent rows in FK-safe order and preserves audit logs.
        with _connect() as conn:
            result = conn.execute(
                "SELECT control.delete_project_metadata(%s) AS deleted",
                (project["id"],),
            ).fetchone()
            if not result or not result["deleted"]:
                raise HTTPException(404, "Proyecto no encontrado.")

        storage_root = Path(os.getenv("DRAGONBASE_STORAGE_PATH", "/var/lib/dragonbase/storage"))
        shutil.rmtree(storage_root / str(project["id"]), ignore_errors=True)
    except HTTPException:
        raise
    except psycopg.Error as exc:
        raise HTTPException(400, f"No se pudo eliminar el proyecto: {exc.__class__.__name__}") from exc
    return {"deleted": True, "id": str(project["id"]), "name": project["name"]}


def _table_exists(conn: psycopg.Connection, schema: str, table: str) -> bool:
    return bool(conn.execute(
        "SELECT 1 FROM information_schema.tables WHERE table_schema = %s AND table_name = %s",
        (schema, table),
    ).fetchone())




def _secure_project_tables(conn: psycopg.Connection) -> None:
    """Enable deny-by-default RLS on every user table within the caller's transaction."""
    tables = conn.execute("""
        SELECT table_schema, table_name FROM information_schema.tables
        WHERE table_type='BASE TABLE' AND table_schema NOT IN ('information_schema','dragonbase_internal')
          AND table_schema NOT LIKE 'pg_%'
    """).fetchall()
    for item in tables:
        table_ref = sql.SQL("{}.{}").format(
            sql.Identifier(item["table_schema"]), sql.Identifier(item["table_name"])
        )
        conn.execute(sql.SQL("ALTER TABLE {} ENABLE ROW LEVEL SECURITY").format(table_ref))
        conn.execute(sql.SQL("ALTER TABLE {} FORCE ROW LEVEL SECURITY").format(table_ref))
        conn.execute(sql.SQL("DROP POLICY IF EXISTS db_service_role_all ON {}").format(table_ref))
        conn.execute(sql.SQL(
            "CREATE POLICY db_service_role_all ON {} FOR ALL "
            "USING (current_setting('dragonbase.api_role', true) = 'service_role') "
            "WITH CHECK (current_setting('dragonbase.api_role', true) = 'service_role')"
        ).format(table_ref))


def _table_metadata(conn: psycopg.Connection, schema: str, table: str) -> dict[str, Any]:
    _valid_identifier(schema, "esquema")
    _valid_identifier(table, "tabla")
    if not _table_exists(conn, schema, table):
        raise HTTPException(404, f"No existe la tabla {schema}.{table}.")
    columns = conn.execute("""
        SELECT c.column_name AS name, c.data_type, c.udt_name, c.is_nullable,
               c.column_default, c.is_identity, c.is_generated, c.ordinal_position
        FROM information_schema.columns c
        WHERE c.table_schema = %s AND c.table_name = %s
        ORDER BY c.ordinal_position
    """, (schema, table)).fetchall()
    constraints = conn.execute("""
        SELECT tc.constraint_type, kcu.column_name
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
          ON tc.constraint_name = kcu.constraint_name
         AND tc.constraint_schema = kcu.constraint_schema
         AND tc.table_name = kcu.table_name
        WHERE tc.table_schema = %s AND tc.table_name = %s
    """, (schema, table)).fetchall()
    primary = [r["column_name"] for r in constraints if r["constraint_type"] == "PRIMARY KEY"]
    unique = [r["column_name"] for r in constraints if r["constraint_type"] == "UNIQUE"]
    for col in columns:
        col["nullable"] = col.pop("is_nullable") == "YES"
        col["identity"] = col.pop("is_identity") == "YES"
        col["generated"] = col.pop("is_generated") != "NEVER"
        col["primary"] = col["name"] in primary
        col["unique"] = col["name"] in unique
    indexes = conn.execute("""
        SELECT indexname AS name, indexdef AS definition
        FROM pg_indexes WHERE schemaname = %s AND tablename = %s ORDER BY indexname
    """, (schema, table)).fetchall()
    foreign = conn.execute("""
        SELECT kcu.column_name AS column, ccu.table_schema || '.' || ccu.table_name || '(' || ccu.column_name || ')' AS reference
        FROM information_schema.table_constraints tc
        JOIN information_schema.key_column_usage kcu
          ON tc.constraint_name=kcu.constraint_name AND tc.constraint_schema=kcu.constraint_schema
        JOIN information_schema.constraint_column_usage ccu
          ON ccu.constraint_name=tc.constraint_name AND ccu.constraint_schema=tc.constraint_schema
        WHERE tc.constraint_type='FOREIGN KEY' AND tc.table_schema=%s AND tc.table_name=%s
    """, (schema, table)).fetchall()
    for col in columns:
        matches = [f["reference"] for f in foreign if f["column"] == col["name"]]
        col["foreign"] = matches[0] if matches else None
    count = conn.execute(
        sql.SQL("SELECT COUNT(*) AS total FROM {}.{}").format(sql.Identifier(schema), sql.Identifier(table))
    ).fetchone()["total"]
    return {"schema": schema, "name": table, "columns": columns, "primary_key": primary, "indexes": indexes, "foreign_keys": foreign, "total_rows": count}


@app.get("/api/v1/projects/{project_id}/tables", dependencies=[Depends(_project_admin)])
def list_tables(project_id: str):
    project = _project(project_id)
    with _project_db(project) as conn:
        rows = conn.execute("""
            SELECT t.table_schema AS schema, t.table_name AS name,
                   CASE t.table_type WHEN 'BASE TABLE' THEN 'TABLE' ELSE t.table_type END AS kind,
                   (SELECT COUNT(*) FROM information_schema.columns c
                    WHERE c.table_schema=t.table_schema AND c.table_name=t.table_name) AS columns,
                   COALESCE(s.n_live_tup, 0) AS estimated_rows
            FROM information_schema.tables t
            LEFT JOIN pg_stat_user_tables s ON s.schemaname=t.table_schema AND s.relname=t.table_name
            WHERE t.table_type IN ('BASE TABLE','VIEW')
              AND t.table_schema NOT IN ('information_schema','dragonbase_internal')
              AND NOT (t.table_schema='public' AND t.table_name='dragonbase_documents')
              AND t.table_schema NOT LIKE 'pg_%'
            ORDER BY t.table_schema, t.table_name
        """).fetchall()
    return jsonable_encoder({"items": rows})


@app.post("/api/v1/projects/{project_id}/tables", status_code=201, dependencies=[Depends(_project_admin)])
def create_table(project_id: str, payload: TableCreate):
    project = _project(project_id)
    schema = _valid_identifier(payload.schema, "esquema")
    table = _valid_identifier(payload.name, "tabla")
    names = [c.name for c in payload.columns]
    if len(names) != len(set(names)):
        raise HTTPException(422, "Hay nombres de columnas duplicados.")
    if any(not IDENTIFIER_RE.fullmatch(n) for n in names):
        raise HTTPException(422, "Una columna contiene un nombre no válido.")
    if sum(1 for c in payload.columns if c.primary) > 1:
        raise HTTPException(422, "Esta versión admite una sola columna de clave primaria al crear desde el explorador.")
    definitions: list[sql.Composable] = []
    if not any(c.primary for c in payload.columns) and "id" not in names:
        definitions.append(sql.SQL('"id" BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY'))
    for col in payload.columns:
        kind = ALLOWED_TYPES.get(col.type.strip().lower())
        if not kind:
            raise HTTPException(422, f"Tipo de dato no permitido: {col.type}")
        definition = sql.SQL("{} {}{}").format(
            sql.Identifier(col.name),
            sql.SQL(kind),
            sql.SQL(" NOT NULL") if (not col.nullable or col.primary) else sql.SQL(""),
        )
        if col.primary:
            definition += sql.SQL(" PRIMARY KEY")
        elif col.unique:
            definition += sql.SQL(" UNIQUE")
        definitions.append(definition)
    if "created_at" not in names:
        definitions.append(sql.SQL('"created_at" TIMESTAMPTZ NOT NULL DEFAULT NOW()'))
    try:
        with _project_db(project) as conn:
            conn.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
            conn.execute(sql.SQL("CREATE TABLE {}.{} ({})").format(
                sql.Identifier(schema), sql.Identifier(table), sql.SQL(", ").join(definitions)
            ))
            _secure_project_tables(conn)
            metadata = _table_metadata(conn, schema, table)
        from app.extended import _ensure_project_surface
        _ensure_project_surface(__import__(__name__, fromlist=["*"]), project)
    except psycopg.errors.DuplicateTable:
        raise HTTPException(409, f"La tabla {schema}.{table} ya existe.")
    except psycopg.Error as exc:
        raise HTTPException(400, f"No se pudo crear la tabla: {exc.__class__.__name__}")
    return jsonable_encoder(metadata)


@app.get("/api/v1/projects/{project_id}/tables/{schema}/{table}", dependencies=[Depends(_project_admin)])
def inspect_table(
    project_id: str,
    schema: str,
    table: str,
    limit: int = Query(100, ge=1, le=MAX_ROWS),
    offset: int = Query(0, ge=0),
):
    project = _project(project_id)
    with _project_db(project) as conn:
        metadata = _table_metadata(conn, schema, table)
        order_clause = sql.SQL(" ORDER BY {}").format(sql.Identifier(metadata["primary_key"][0])) if metadata["primary_key"] else sql.SQL("")
        stmt = sql.SQL("SELECT * FROM {}.{}{} LIMIT %s OFFSET %s").format(sql.Identifier(schema), sql.Identifier(table), order_clause)
        rows = conn.execute(stmt, (limit, offset)).fetchall()
    return jsonable_encoder({**metadata, "rows": rows, "limit": limit, "offset": offset})


def _validated_values(conn: psycopg.Connection, schema: str, table: str, values: dict[str, Any], allow_empty: bool = False) -> list[str]:
    if not values and not allow_empty:
        raise HTTPException(422, "No se recibieron campos para guardar.")
    known = {c["name"] for c in _table_metadata(conn, schema, table)["columns"]}
    keys = list(values.keys())
    for key in keys:
        _valid_identifier(key, "columna")
    unknown = set(keys) - known
    if unknown:
        raise HTTPException(422, f"Columnas desconocidas: {', '.join(sorted(unknown))}")
    return keys


def _adapt_values(conn: psycopg.Connection, schema: str, table: str, values: dict[str, Any], keys: list[str]) -> list[Any]:
    metadata = {c["name"]: c["data_type"].lower() for c in _table_metadata(conn, schema, table)["columns"]}
    adapted: list[Any] = []
    for key in keys:
        value = values[key]
        dtype = metadata.get(key)
        try:
            if value is not None and dtype == "jsonb" and isinstance(value, (dict, list)):
                value = Jsonb(value)
            elif value is not None and dtype == "json" and isinstance(value, (dict, list)):
                value = Json(value)
            elif value is not None and dtype == "uuid" and not isinstance(value, uuid.UUID):
                value = uuid.UUID(str(value))
            elif value is not None and dtype == "date" and not isinstance(value, date):
                value = date.fromisoformat(str(value))
            elif value is not None and dtype.startswith("timestamp") and not isinstance(value, datetime):
                value = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, f"El valor de la columna {key} no es válido para {dtype}.") from exc
        adapted.append(value)
    return adapted


@app.post("/api/v1/projects/{project_id}/tables/{schema}/{table}/rows", status_code=201, dependencies=[Depends(_project_admin)])
def insert_row(project_id: str, schema: str, table: str, payload: RowCreate):
    project = _project(project_id)
    with _project_db(project) as conn:
        keys = _validated_values(conn, schema, table, payload.values, allow_empty=True)
        if keys:
            stmt = sql.SQL("INSERT INTO {}.{} ({}) VALUES ({}) RETURNING *").format(
                sql.Identifier(schema), sql.Identifier(table),
                sql.SQL(", ").join(map(sql.Identifier, keys)),
                sql.SQL(", ").join(sql.Placeholder() for _ in keys),
            )
            params = _adapt_values(conn, schema, table, payload.values, keys)
        else:
            stmt = sql.SQL("INSERT INTO {}.{} DEFAULT VALUES RETURNING *").format(
                sql.Identifier(schema), sql.Identifier(table)
            )
            params = []
        try:
            row = conn.execute(stmt, params).fetchone()
        except psycopg.Error as exc:
            raise HTTPException(400, f"No se pudo insertar el registro: {exc.__class__.__name__}")
    return jsonable_encoder(row)


@app.patch("/api/v1/projects/{project_id}/tables/{schema}/{table}/rows/{row_id}", dependencies=[Depends(_project_admin)])
def update_row(project_id: str, schema: str, table: str, row_id: str, payload: RowUpdate):
    project = _project(project_id)
    with _project_db(project) as conn:
        metadata = _table_metadata(conn, schema, table)
        if len(metadata["primary_key"]) != 1:
            raise HTTPException(409, "La edición visual requiere una clave primaria de una sola columna. Usa SQL Studio para claves compuestas.")
        pk = metadata["primary_key"][0]
        keys = _validated_values(conn, schema, table, payload.values)
        keys = [k for k in keys if k != pk]
        if not keys:
            raise HTTPException(422, "No hay campos editables.")
        assignments = sql.SQL(", ").join(sql.SQL("{} = {}").format(sql.Identifier(k), sql.Placeholder()) for k in keys)
        stmt = sql.SQL("UPDATE {}.{} SET {} WHERE {}::text = %s RETURNING *").format(
            sql.Identifier(schema), sql.Identifier(table), assignments, sql.Identifier(pk)
        )
        try:
            row = conn.execute(stmt, _adapt_values(conn, schema, table, payload.values, keys) + [row_id]).fetchone()
        except psycopg.Error as exc:
            raise HTTPException(400, f"No se pudo actualizar: {exc.__class__.__name__}")
        if not row:
            raise HTTPException(404, "Registro no encontrado.")
    return jsonable_encoder(row)


@app.delete("/api/v1/projects/{project_id}/tables/{schema}/{table}/rows/{row_id}", dependencies=[Depends(_project_admin)])
def delete_row(project_id: str, schema: str, table: str, row_id: str):
    project = _project(project_id)
    with _project_db(project) as conn:
        metadata = _table_metadata(conn, schema, table)
        if len(metadata["primary_key"]) != 1:
            raise HTTPException(409, "La eliminación visual requiere una clave primaria simple. Usa SQL Studio para claves compuestas.")
        pk = metadata["primary_key"][0]
        stmt = sql.SQL("DELETE FROM {}.{} WHERE {}::text = %s RETURNING {}").format(
            sql.Identifier(schema), sql.Identifier(table), sql.Identifier(pk), sql.Identifier(pk)
        )
        row = conn.execute(stmt, (row_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Registro no encontrado.")
    return {"deleted": True, "id": str(row[pk])}


@app.post("/api/v1/projects/{project_id}/sql/execute", dependencies=[Depends(_project_admin)])
def execute_sql(project_id: str, payload: SQLExecute):
    project = _project(project_id)
    query = payload.query.strip()
    statements = [s for s in sqlparse.split(query) if s.strip()]
    if len(statements) != 1:
        raise HTTPException(422, "Por seguridad, SQL Studio ejecuta una sola sentencia a la vez.")
    normalized_query = sqlparse.format(query, strip_comments=True)
    if BLOCKED_SQL.search(normalized_query):
        raise HTTPException(403, "Esta sentencia administra el servidor o sale del alcance del proyecto y está bloqueada en esta versión local.")
    if re.search(r"\bpg_sleep\s*\(", query, re.IGNORECASE):
        raise HTTPException(403, "pg_sleep no está permitido en SQL Studio.")
    try:
        with _project_db(project) as conn:
            with conn.transaction():
                conn.execute("SELECT set_config('statement_timeout', %s, true)", (f"{SQL_TIMEOUT_MS}ms",)).fetchone()
                conn.execute("SELECT set_config('lock_timeout', '3000ms', true)").fetchone()
                statement_type = sqlparse.parse(query)[0].get_type().upper()
                if re.search(r"\bSELECT\s+INTO\b", query, re.IGNORECASE):
                    raise HTTPException(403, "SELECT INTO no está habilitado; usa CREATE TABLE AS SELECT.")
                if statement_type == "SELECT":
                    # A named cursor streams results so the API only transfers a bounded page.
                    with conn.cursor(name=f"dragonbase_{uuid.uuid4().hex[:10]}") as cur:
                        cur.execute(query)
                        columns = [d.name for d in cur.description] if cur.description else []
                        records = cur.fetchmany(MAX_ROWS + 1) if columns else []
                        truncated = len(records) > MAX_ROWS
                        rows = [dict(r) for r in records[:MAX_ROWS]]
                        row_count = len(rows)
                        command = "SELECT"
                else:
                    with conn.cursor() as cur:
                        cur.execute(query)
                        command = (cur.statusmessage or statement_type or "OK").split()[0]
                        if cur.description:
                            columns = [d.name for d in cur.description]
                            records = cur.fetchmany(MAX_ROWS + 1)
                            truncated = len(records) > MAX_ROWS
                            rows = [dict(r) for r in records[:MAX_ROWS]]
                            row_count = len(rows)
                        else:
                            columns, rows, row_count, truncated = [], [], max(cur.rowcount, 0), False
                if statement_type in {"CREATE", "ALTER", "DROP"}:
                    _secure_project_tables(conn)
        if statement_type in {"CREATE", "ALTER", "DROP"}:
            from app.extended import _ensure_project_surface
            _ensure_project_surface(__import__(__name__, fromlist=["*"]), project)
    except psycopg.Error as exc:
        message = str(exc).strip().splitlines()[0][:500] if str(exc).strip() else exc.__class__.__name__
        raise HTTPException(400, f"{message}")
    return jsonable_encoder({
        "command": command,
        "columns": columns,
        "rows": rows,
        "rowCount": row_count,
        "truncated": truncated,
        "maxRows": MAX_ROWS,
    })


def _purge_expired_secure_reports() -> int:
    """Invalidate expired OTP/access codes and erase encrypted vault blobs."""
    with _connect() as conn:
        exists = conn.execute("SELECT to_regclass('control.report_vault') IS NOT NULL AS present").fetchone()
        if not exists or not exists["present"]:
            return 0
        result = conn.execute(
            "UPDATE control.report_vault SET status='expired',access_key_hash=NULL,owner_code_hash=NULL, "
            "wrapped_pdf_password=NULL,password_nonce=NULL,encrypted_pdf=%s "
            "WHERE (status='pending_owner_verification' AND owner_code_expires_at<=NOW()) "
            "OR (status='ready' AND access_expires_at<=NOW())",
            (b"",),
        )
        return max(int(result.rowcount or 0), 0)


def _report_master_key() -> bytes:
    try:
        key = bytes.fromhex(REPORT_MASTER_KEY_HEX)
    except ValueError:
        key = b""
    if len(key) != 32:
        raise HTTPException(503, "Falta DRAGONBASE_REPORT_MASTER_KEY de 64 caracteres hexadecimales. Ejecuta el configurador actualizado.")
    return key


def _report_smtp_ready() -> tuple[str, int, str, str, str, bool]:
    host = os.getenv("DRAGONBASE_SMTP_HOST", "").strip()
    sender = os.getenv("DRAGONBASE_SMTP_FROM", "").strip()
    if not host or not sender:
        raise HTTPException(503, "El correo seguro no está configurado. Completa DRAGONBASE_SMTP_HOST y DRAGONBASE_SMTP_FROM en el archivo .env.")
    try:
        port = int(os.getenv("DRAGONBASE_SMTP_PORT", "587"))
    except ValueError:
        raise HTTPException(503, "DRAGONBASE_SMTP_PORT debe ser un puerto numérico.")
    username = os.getenv("DRAGONBASE_SMTP_USER", "").strip()
    # Google displays app passwords in groups separated by spaces. Remove those
    # display spaces before SMTP AUTH, matching the standalone connectivity test.
    password = "".join(os.getenv("DRAGONBASE_SMTP_PASSWORD", "").split())
    if not username or not password:
        raise HTTPException(503, "Faltan DRAGONBASE_SMTP_USER o DRAGONBASE_SMTP_PASSWORD en la configuración SMTP.")
    return (host, port, username, password, sender,
            os.getenv("DRAGONBASE_SMTP_SSL", "false").strip().lower() in {"1", "true", "yes"})


def _send_report_email(to_address: str, subject: str, body: str) -> None:
    host, port, username, password, sender, use_ssl = _report_smtp_ready()
    message = EmailMessage()
    message["From"] = sender
    message["To"] = to_address
    message["Subject"] = subject
    message.set_content(body)
    try:
        if use_ssl:
            with smtplib.SMTP_SSL(host, port, timeout=20, context=ssl.create_default_context()) as server:
                if username:
                    server.login(username, password)
                server.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=20) as server:
                server.ehlo()
                server.starttls(context=ssl.create_default_context())
                server.ehlo()
                if username:
                    server.login(username, password)
                server.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        # Never put credentials, OTPs or access codes into logs or exception text.
        raise HTTPException(503, f"No se pudo entregar el correo seguro ({exc.__class__.__name__}). Revisa la configuración SMTP.")


def _report_secret_hash(secret_value: str, namespace: str) -> str:
    return hmac.new(_report_master_key(), (namespace + ":" + secret_value).encode("utf-8"), hashlib.sha256).hexdigest()


def _mask_email(value: str) -> str:
    try:
        local, domain = value.split("@", 1)
        return (local[:1] + "***@" + domain) if local else "***@" + domain
    except ValueError:
        return "***"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _generate_project_report(project_id: str, payload: ReportCreate, runtime_context: dict[str, Any] | None = None, *, pdf_password: str = "", return_data: bool = False, report_id_override: str | None = None):
    """Shared report generator; public callers retain their RLS runtime context."""
    project = _project(project_id)
    if payload.schema_name != "public":
        raise HTTPException(403, "Los informes de esta versión solo permiten fuentes del esquema public.")
    _valid_identifier(payload.table_name, "tabla")
    if payload.date_column:
        _valid_identifier(payload.date_column, "columna de fecha")
    if payload.date_from and payload.date_to and payload.date_from > payload.date_to:
        raise HTTPException(422, "La fecha inicial no puede ser posterior a la fecha final.")
    if (payload.date_from or payload.date_to) and not payload.date_column:
        raise HTTPException(422, "Selecciona una columna de fecha para aplicar el periodo.")

    sensitive_column = re.compile(r"(password|passwd|secret|token|api[_-]?key|key_hash|refresh|credential|private[_-]?key)", re.I)
    with _project_db(project) as conn:
        if runtime_context is not None:
            # Replace the trusted Studio context with the authenticated public API
            # identity so row-level policies are applied during report selection.
            conn.execute("SELECT set_config('dragonbase.project_id', %s, false)", (project_id,))
            conn.execute("SELECT set_config('dragonbase.user_id', %s, false)", (runtime_context.get("user_id") or "",))
            conn.execute("SELECT set_config('dragonbase.user_role', %s, false)", (runtime_context.get("user_role", "anon"),))
            conn.execute("SELECT set_config('dragonbase.api_role', %s, false)", ("service_role" if runtime_context.get("kind") == "service" else "anon",))
        metadata = _table_metadata(conn, payload.schema_name, payload.table_name)
        available = [column["name"] for column in metadata["columns"]]
        if not available:
            raise HTTPException(422, "La tabla no contiene columnas exportables.")
        requested = payload.columns or [name for name in available if not sensitive_column.search(name)]
        if not requested:
            raise HTTPException(422, "Selecciona al menos una columna exportable.")
        if len(set(requested)) != len(requested):
            raise HTTPException(422, "La lista de columnas contiene duplicados.")
        unknown = set(requested) - set(available)
        if unknown:
            raise HTTPException(422, "Hay columnas que no pertenecen a la tabla seleccionada.")
        blocked = [name for name in requested if sensitive_column.search(name)]
        if blocked:
            raise HTTPException(403, "El informe no permite exportar columnas de credenciales, tokens o secretos.")
        if payload.date_column:
            type_by_name = {column["name"]: str(column.get("data_type", "")).lower() for column in metadata["columns"]}
            date_type = type_by_name.get(payload.date_column)
            if date_type not in {"date", "timestamp without time zone", "timestamp with time zone"}:
                raise HTTPException(422, "La columna de periodo debe ser DATE o TIMESTAMP.")

        conditions = []
        params: list[Any] = []
        date_filter_label = "Sin filtro de fecha"
        if payload.date_column:
            ident = sql.Identifier(payload.date_column)
            if payload.date_from:
                conditions.append(sql.SQL("{}::date >= %s").format(ident))
                params.append(payload.date_from)
            if payload.date_to:
                conditions.append(sql.SQL("{}::date <= %s").format(ident))
                params.append(payload.date_to)
            if payload.date_from or payload.date_to:
                date_filter_label = f"{payload.date_from.isoformat() if payload.date_from else '—'} a {payload.date_to.isoformat() if payload.date_to else '—'} · {payload.date_column}"
        where_clause = sql.SQL(" WHERE ") + sql.SQL(" AND ").join(conditions) if conditions else sql.SQL("")
        columns_sql = sql.SQL(", ").join(sql.Identifier(name) for name in requested)
        relation = sql.SQL("{}.{}").format(sql.Identifier(payload.schema_name), sql.Identifier(payload.table_name))
        matched_rows = conn.execute(sql.SQL("SELECT COUNT(*) AS total FROM {}{}").format(relation, where_clause), params).fetchone()["total"]
        primary_key = metadata["primary_key"][0] if len(metadata["primary_key"]) == 1 else None
        order_clause = sql.SQL(" ORDER BY {}").format(sql.Identifier(primary_key)) if primary_key else sql.SQL("")
        statement = sql.SQL("SELECT {} FROM {}{}{} LIMIT %s").format(columns_sql, relation, where_clause, order_clause)
        rows = conn.execute(statement, params + [payload.max_rows + 1]).fetchall()
        truncated = len(rows) > payload.max_rows
        rows = rows[:payload.max_rows]

    report_id = report_id_override or str(uuid.uuid4())
    # Public user reports are watermarked with the verified account identity, not
    # the free-text recipient supplied by the browser. Studio exports retain a label.
    effective_recipient = (
        runtime_context.get("user_display_name") or runtime_context.get("user_email") or runtime_context.get("user_id")
        if runtime_context and runtime_context.get("user_id")
        else payload.recipient
    )
    pdf_bytes = build_report_pdf(
        report_id=report_id,
        organization=payload.organization.strip() or "Organización no especificada",
        report_title=payload.report_title.strip(),
        period_label=payload.period_label.strip() or "Periodo no especificado",
        recipient=str(effective_recipient).strip(),
        classification=payload.classification,
        project_name=project["name"],
        database_name=project["database_name"],
        schema_name=payload.schema_name,
        table_name=payload.table_name,
        columns=requested,
        rows=rows,
        matched_rows=matched_rows,
        truncated=truncated,
        summary=payload.summary,
        date_filter_label=date_filter_label,
        logo_path=BRAND_EMBLEM_FILE,
        user_password=pdf_password,
        secure_delivery=bool(pdf_password),
    )
    digest = hashlib.sha256(pdf_bytes).hexdigest()
    if runtime_context is None:
        actor_type, actor_id = "system", "dragonbase-studio-admin"
    else:
        actor_type = "user" if runtime_context.get("user_id") else "api_key"
        actor_id = runtime_context.get("user_id") or runtime_context.get("key_id") or "public-api"
    if not return_data:
        with _connect() as conn:
            conn.execute(
                "INSERT INTO control.audit_logs(project_id,actor_type,actor_id,action,resource_type,resource_id,metadata) "
                "VALUES (%s,%s,%s,'report.pdf_generated','report',%s,%s)",
                (uuid.UUID(project_id), actor_type, str(actor_id)[:180], report_id,
                 Jsonb({"organization": payload.organization, "title": payload.report_title,
                        "period": payload.period_label, "schema": payload.schema_name,
                        "table": payload.table_name, "columns": requested,
                        "rows_included": len(rows), "rows_matched": matched_rows,
                        "truncated": truncated, "classification": payload.classification,
                        "recipient": str(effective_recipient), "sha256": digest})),
            )
    safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", payload.report_title.strip()).strip("_")[:60] or "Informe"
    filename = f"DragonBase_{safe_name}_{report_id[:8]}.pdf"
    if return_data:
        return {"pdf_bytes": pdf_bytes, "report_id": report_id, "sha256": digest, "filename": filename,
                "recipient": str(effective_recipient), "rows_included": len(rows), "rows_matched": matched_rows,
                "truncated": truncated}
    return StreamingResponse(
        BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store, private",
            "Pragma": "no-cache",
            "X-Content-Type-Options": "nosniff",
            "X-DragonBase-Report-ID": report_id,
            "X-DragonBase-Report-SHA256": digest,
        },
    )


@app.post("/api/v1/projects/{project_id}/reports/pdf", dependencies=[Depends(_project_admin)])
def create_project_report_legacy(project_id: str, payload: ReportCreate):
    """Block immediate unverified exports; secure report delivery is the supported flow."""
    _project(project_id)
    raise HTTPException(410, "La exportación inmediata fue deshabilitada. Usa /reports/secure/request y verifica el correo del propietario.")


@app.get("/api/v1/projects/{project_id}/reports/history", dependencies=[Depends(_project_admin)])
def project_report_history(project_id: str, limit: int = Query(20, ge=1, le=100)):
    _project(project_id)
    with _connect() as conn:
        rows = conn.execute(
            "SELECT a.id, a.metadata->>'recipient' AS recipient, a.resource_id AS report_id, a.metadata, a.created_at, "
            "v.status AS delivery_status, v.access_expires_at, v.access_redeemed_at "
            "FROM control.audit_logs a LEFT JOIN control.report_vault v ON v.report_id::text=a.resource_id "
            "WHERE a.project_id=%s AND a.action='report.pdf_generated' "
            "ORDER BY a.id DESC LIMIT %s",
            (uuid.UUID(project_id), limit),
        ).fetchall()
    return jsonable_encoder({"items": rows})


@app.post("/api/v1/projects/{project_id}/reports/secure/request", dependencies=[Depends(_project_admin)])
def request_secure_project_report(
    project_id: str,
    payload: SecureReportCreate,
    authorization: str | None = Header(default=None, alias="Authorization"),
):
    """Studio endpoint: keep the public FastAPI body contract unchanged."""
    return _request_secure_project_report(
        project_id, payload, authorization=authorization, runtime_context=None
    )


def _request_secure_project_report(
    project_id: str,
    payload: SecureReportCreate,
    *,
    authorization: str | None = None,
    runtime_context: dict[str, Any] | None = None,
):
    """Shared secure-report implementation for Studio and authenticated API callers.

    The runtime context is deliberately an internal keyword-only argument, not a
    FastAPI parameter, so it cannot become a client-controlled request-body field.
    """
    owner_email = str(payload.owner_email).strip().lower()
    recipient_email = str(payload.recipient_email).strip().lower()
    if runtime_context is not None:
        # Public API callers have already passed API-key, scope and live-session
        # validation in app.extended. Re-check ownership here before generating.
        runtime_owner_email = str(runtime_context.get("user_email") or "").strip().lower()
        if runtime_owner_email and owner_email != runtime_owner_email:
            raise HTTPException(403, "El correo del propietario debe coincidir con la cuenta autenticada.")
    elif authorization:
        from app.tenancy import platform_context
        platform_user = platform_context(__import__(__name__, fromlist=["*"]), authorization)
        if owner_email != platform_user["email"].lower():
            raise HTTPException(403, "El correo del propietario debe coincidir con la cuenta autenticada de la organización.")
    if owner_email == recipient_email:
        raise HTTPException(422, "El correo del destinatario debe ser distinto al del propietario para mantener separados los canales de entrega.")
    # Validate the request and authenticated owner before checking external SMTP
    # availability. Invalid requests should return their domain error even when
    # the mail service is not configured; valid requests still require SMTP.
    master = _report_master_key()
    _report_smtp_ready()
    _purge_expired_secure_reports()
    report_id = str(uuid.uuid4())
    verification_code = f"{secrets.randbelow(1_000_000):06d}"
    pdf_password = secrets.token_urlsafe(32)
    # This is an administrative Studio endpoint, not a public runtime request.
    # Keep the request body as the SecureReportCreate object itself; adding an
    # un-declared dict parameter here would make FastAPI require {"payload": ...}.
    generated = _generate_project_report(
        project_id, payload, runtime_context=runtime_context,
        pdf_password=pdf_password, return_data=True, report_id_override=report_id,
    )
    if generated["report_id"] != report_id:
        raise HTTPException(500, "El identificador del informe no coincide con el vault seguro.")
    pdf_bytes = generated["pdf_bytes"]
    if len(pdf_bytes) > 25 * 1024 * 1024:
        raise HTTPException(413, "El informe supera el máximo de 25 MB para el vault seguro.")
    pdf_nonce = secrets.token_bytes(12)
    password_nonce = secrets.token_bytes(12)
    aes = AESGCM(master)
    encrypted_pdf = aes.encrypt(pdf_nonce, pdf_bytes, report_id.encode("ascii"))
    encrypted_password = aes.encrypt(password_nonce, pdf_password.encode("utf-8"), ("pdf-password:" + report_id).encode("ascii"))
    now = _utcnow()
    owner_code_expires = now + timedelta(minutes=10)
    access_hours = int(payload.access_hours)
    # The recipient's one-time download key will be generated only after owner verification.
    if runtime_context is None:
        audit_actor_type, audit_actor_id = "system", "dragonbase-studio-admin"
    else:
        audit_actor_type = "user" if runtime_context.get("user_id") else "api_key"
        audit_actor_id = runtime_context.get("user_id") or runtime_context.get("key_id") or "public-api"
    audit_actor_id = str(audit_actor_id)[:180]
    with _connect() as conn:
        conn.execute(
            "INSERT INTO control.report_vault("
            "report_id,project_id,organization,report_title,period_label,owner_name,owner_email,recipient_email,classification,filename,"
            "encrypted_pdf,pdf_nonce,wrapped_pdf_password,password_nonce,owner_code_hash,owner_code_expires_at,access_hours,expires_at,pdf_sha256,metadata) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (uuid.UUID(report_id), uuid.UUID(project_id), payload.organization.strip() or "Organización no especificada",
             payload.report_title.strip(), payload.period_label.strip(), payload.owner_name.strip(),
             owner_email, recipient_email, payload.classification, generated["filename"],
             encrypted_pdf, pdf_nonce, encrypted_password, password_nonce,
             _report_secret_hash(verification_code, "owner-verify"), owner_code_expires, access_hours,
             now + timedelta(hours=access_hours), generated["sha256"],
             Jsonb({"schema": payload.schema_name, "table": payload.table_name, "columns": payload.columns,
                    "rows_included": generated["rows_included"], "rows_matched": generated["rows_matched"],
                    "truncated": generated["truncated"], "summary": payload.summary[:500]})),
        )
        # Vault and generated-event audit commit together; neither can be orphaned.
        conn.execute(
            "INSERT INTO control.audit_logs(project_id,actor_type,actor_id,action,resource_type,resource_id,metadata) "
            "VALUES (%s,%s,%s,'report.pdf_generated','report',%s,%s)",
            (uuid.UUID(project_id), audit_actor_type, audit_actor_id, report_id,
             Jsonb({"organization": payload.organization, "title": payload.report_title,
                    "period": payload.period_label, "schema": payload.schema_name,
                    "table": payload.table_name, "columns": payload.columns,
                    "rows_included": generated["rows_included"], "rows_matched": generated["rows_matched"],
                    "truncated": generated["truncated"], "classification": payload.classification,
                    "recipient": payload.recipient, "sha256": generated["sha256"]})),
        )
        conn.execute(
            "INSERT INTO control.audit_logs(project_id,actor_type,actor_id,action,resource_type,resource_id,metadata) "
            "VALUES (%s,%s,%s,'report.secure_requested','report',%s,%s)",
            (uuid.UUID(project_id), audit_actor_type, audit_actor_id, report_id,
             Jsonb({"owner_email": owner_email, "recipient_email": recipient_email,
                    "access_hours": access_hours, "sha256": generated["sha256"]})),
        )

    try:
        # The owner OTP must go to the validated owner mailbox, never recipient_email.
        _send_report_email(
            owner_email,
            f"DragonBase: confirma la emisión del informe {report_id[:8]}",
            f"Hola {payload.owner_name.strip()},\\n\\nSe solicitó emitir el informe '{payload.report_title}' para {payload.organization or 'tu organización'}.\\n"
            f"Código de confirmación: {verification_code}\\nVigencia del código: 10 minutos. Máximo 5 intentos.\\n\\n"
            "Si no solicitaste este documento, ignora este mensaje y revisa los accesos de tu cuenta.\\n"
            "DragonBase nunca te pedirá que respondas este correo con tu contraseña.",
        )
    except Exception as exc:
        # Remove the pending vault row and success audit events after SMTP rejection.
        # Record only the failure stage and exception class; never log OTPs or secrets.
        try:
            with _connect() as conn:
                conn.execute("DELETE FROM control.report_vault WHERE report_id=%s", (uuid.UUID(report_id),))
                conn.execute(
                    "DELETE FROM control.audit_logs WHERE resource_id=%s "
                    "AND action IN ('report.pdf_generated','report.secure_requested')",
                    (report_id,),
                )
                conn.execute(
                    "INSERT INTO control.audit_logs(project_id,actor_type,actor_id,action,resource_type,resource_id,metadata) "
                    "VALUES (%s,%s,%s,'report.secure_delivery_failed','report',%s,%s)",
                    (uuid.UUID(project_id), audit_actor_type, audit_actor_id, report_id,
                     Jsonb({"stage": "owner_otp", "error_type": type(exc).__name__})),
                )
        except Exception:
            pass
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(
            503,
            f"No se pudo confirmar el envío del código al propietario ({type(exc).__name__}). "
            "La solicitud pendiente fue cancelada; vuelve a intentarlo.",
        ) from None
    return {"report_id": report_id, "status": "pending_owner_verification",
            "owner_email": _mask_email(owner_email),
            "recipient_email": _mask_email(recipient_email),
            "verification_expires_minutes": 10, "access_valid_hours": access_hours,
            "message": "Se envió un código de confirmación al correo del propietario."}


@app.post("/api/v1/projects/{project_id}/reports/secure/{report_id}/verify-owner", dependencies=[Depends(_project_admin)])
def verify_secure_report_owner(
    project_id: str,
    report_id: str,
    payload: ReportOwnerVerify,
    authorization: str | None = Header(default=None, alias="Authorization"),
):
    actor_email = None
    if authorization:
        from app.tenancy import platform_context
        actor_email = platform_context(__import__(__name__, fromlist=["*"]), authorization)["email"]
    return _verify_secure_report_owner(project_id, report_id, payload, actor_email=actor_email)


def _verify_secure_report_owner(project_id: str, report_id: str, payload: ReportOwnerVerify, actor_email: str | None = None):
    master = _report_master_key()
    try:
        parsed = uuid.UUID(report_id)
    except ValueError:
        raise HTTPException(404, "Solicitud de informe no encontrada o expirada.")
    invalid_code = False
    expired_code = False
    result = None
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM control.report_vault WHERE report_id=%s AND project_id=%s FOR UPDATE",
            (parsed, uuid.UUID(project_id)),
        ).fetchone()
        if not row or row["owner_verified_at"] is not None or row["owner_code_hash"] is None:
            raise HTTPException(404, "Solicitud de informe no encontrada o expirada.")
        if actor_email and str(actor_email).lower() != row["owner_email"].lower():
            raise HTTPException(403, "La cuenta autenticada no coincide con el correo del propietario.")
        if row["owner_code_attempts"] >= 5 or row["owner_code_expires_at"] <= _utcnow():
            conn.execute(
                "UPDATE control.report_vault SET status='expired',owner_code_hash=NULL,access_key_hash=NULL, "
                "wrapped_pdf_password=NULL,password_nonce=NULL,encrypted_pdf=%s WHERE report_id=%s",
                (b"", parsed),
            )
            expired_code = True
        else:
            expected = _report_secret_hash(payload.verification_code, "owner-verify")
            if not hmac.compare_digest(expected, row["owner_code_hash"]):
                next_attempt = int(row["owner_code_attempts"]) + 1
                if next_attempt >= 5:
                    conn.execute(
                        "UPDATE control.report_vault SET owner_code_attempts=%s,status='expired',owner_code_hash=NULL, "
                        "wrapped_pdf_password=NULL,password_nonce=NULL,encrypted_pdf=%s WHERE report_id=%s",
                        (next_attempt, b"", parsed),
                    )
                    expired_code = True
                else:
                    conn.execute("UPDATE control.report_vault SET owner_code_attempts=%s WHERE report_id=%s", (next_attempt, parsed))
                    invalid_code = True
            else:
                try:
                    pdf_password = AESGCM(master).decrypt(
                        bytes(row["password_nonce"]), bytes(row["wrapped_pdf_password"]),
                        ("pdf-password:" + report_id).encode("ascii"),
                    ).decode("utf-8")
                except Exception:
                    raise HTTPException(500, "No se pudo recuperar la clave de apertura del PDF.")
                access_code = secrets.token_urlsafe(32)
                access_hash = _report_secret_hash(access_code, "recipient-download")
                access_expires = _utcnow() + timedelta(hours=int(row["access_hours"]))
                access_url = f"{REPORT_PUBLIC_URL}/report-access?report_id={report_id}"
                # Separate channels: password to verified owner mailbox; one-time download code to recipient.
                _send_report_email(
                    row["owner_email"],
                    f"DragonBase: clave de apertura del informe {report_id[:8]}",
                    f"Informe: {row['report_title']}\nOrganización: {row['organization']}\n"
                    f"Contraseña de apertura PDF (AES-256):\n{pdf_password}\n\n"
                    "Esta contraseña queda incorporada al cifrado del archivo y no puede revocarse en copias descargadas. "
                    "Compártela con el destinatario por un canal distinto al correo de descarga. No la incluyas en el PDF.",
                )
                _send_report_email(
                    row["recipient_email"],
                    f"DragonBase: documento disponible · {row['report_title']}",
                    f"Se autorizó un documento para ti.\nInforme: {row['report_title']}\n"
                    f"ID del informe: {report_id}\nHuella SHA-256 del PDF: {row['pdf_sha256']}\n"
                    f"Enlace: {access_url}\nCódigo de descarga de un solo uso: {access_code}\n"
                    f"Vence: {access_expires.isoformat()}\n\n"
                    "El código solo permite descargar el archivo una vez. Para abrir el PDF necesitas además la contraseña AES-256 que debe facilitarte el propietario por un canal separado.",
                )
                conn.execute(
                    "UPDATE control.report_vault SET owner_verified_at=NOW(),owner_code_hash=NULL,wrapped_pdf_password=NULL, "
                    "password_nonce=NULL,access_key_hash=%s,access_expires_at=%s,status='ready' WHERE report_id=%s",
                    (access_hash, access_expires, parsed),
                )
                result = {"report_id": report_id, "status": "ready", "recipient_email": _mask_email(row["recipient_email"]),
                          "access_expires_at": access_expires.isoformat(),
                          "message": "Propietario verificado. Se enviaron la contraseña PDF al propietario y el código de descarga al destinatario."}
    # State changes above commit before returning an HTTP error; failed attempts are retained.
    if expired_code:
        raise HTTPException(410, "El código de verificación expiró. Genera una nueva solicitud.")
    if invalid_code:
        raise HTTPException(401, "Código de verificación incorrecto.")
    with _connect() as conn:
        conn.execute(
            "INSERT INTO control.audit_logs(project_id,actor_type,actor_id,action,resource_type,resource_id,metadata) "
            "VALUES (%s,'system','dragonbase-studio-admin','report.secure_released','report',%s,%s)",
            (uuid.UUID(project_id), report_id, Jsonb({"access_expires_at": result["access_expires_at"]})),
        )
    return result


@app.delete("/api/v1/projects/{project_id}/reports/secure/{report_id}", dependencies=[Depends(_project_admin)])
def revoke_secure_report(project_id: str, report_id: str):
    try:
        parsed = uuid.UUID(report_id)
    except ValueError:
        raise HTTPException(404, "Documento no encontrado.")
    with _connect() as conn:
        row = conn.execute(
            "UPDATE control.report_vault SET status='revoked',access_key_hash=NULL,owner_code_hash=NULL, "
            "wrapped_pdf_password=NULL,password_nonce=NULL,encrypted_pdf=%s "
            "WHERE report_id=%s AND project_id=%s AND status IN ('pending_owner_verification','ready') RETURNING report_id",
            (b"", parsed, uuid.UUID(project_id)),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Documento no encontrado o ya utilizado/revocado.")
    with _connect() as conn:
        conn.execute(
            "INSERT INTO control.audit_logs(project_id,actor_type,actor_id,action,resource_type,resource_id,metadata) "
            "VALUES (%s,'system','dragonbase-studio-admin','report.secure_revoked','report',%s,%s)",
            (uuid.UUID(project_id), report_id, Jsonb({"revoked": True})),
        )
    return {"revoked": True, "report_id": report_id}


@app.post("/api/v1/public/reports/{report_id}/download")
def redeem_secure_report(report_id: str, payload: ReportAccessRedeem):
    """Redeem an expiring one-time code; decrypt before atomically consuming the vault copy."""
    master = _report_master_key()
    try:
        parsed = uuid.UUID(report_id)
    except ValueError:
        raise HTTPException(404, "Documento no disponible.")
    code_hash = _report_secret_hash(payload.access_code, "recipient-download")
    expired = False
    invalid = False
    pdf_bytes = None
    audit_values = None
    with _connect() as conn:
        row = conn.execute(
            "SELECT project_id,encrypted_pdf,pdf_nonce,filename,pdf_sha256,access_key_hash,status,access_expires_at,access_redeemed_at "
            "FROM control.report_vault WHERE report_id=%s FOR UPDATE",
            (parsed,),
        ).fetchone()
        if not row or row["status"] != "ready" or row["access_redeemed_at"] is not None or not row["access_key_hash"]:
            invalid = True
        elif row["access_expires_at"] is None or row["access_expires_at"] <= _utcnow():
            conn.execute(
                "UPDATE control.report_vault SET status='expired',access_key_hash=NULL,owner_code_hash=NULL, "
                "wrapped_pdf_password=NULL,password_nonce=NULL,encrypted_pdf=%s WHERE report_id=%s",
                (b"", parsed),
            )
            expired = True
        elif not hmac.compare_digest(code_hash, row["access_key_hash"]):
            invalid = True
        else:
            try:
                # Decrypt before consuming. If the master key or ciphertext is wrong,
                # the transaction rolls back and the recipient can contact the owner.
                pdf_bytes = AESGCM(master).decrypt(
                    bytes(row["pdf_nonce"]), bytes(row["encrypted_pdf"]), report_id.encode("ascii")
                )
            except Exception:
                raise HTTPException(500, "No se pudo descifrar el archivo almacenado. Contacta al administrador.")
            conn.execute(
                "UPDATE control.report_vault SET access_key_hash=NULL,access_redeemed_at=NOW(),status='redeemed',encrypted_pdf=%s "
                "WHERE report_id=%s", (b"", parsed)
            )
            conn.execute(
                "INSERT INTO control.audit_logs(project_id,actor_type,actor_id,action,resource_type,resource_id,metadata) "
                "VALUES (%s,'user','recipient-one-time-code','report.secure_downloaded','report',%s,%s)",
                (row["project_id"], report_id, Jsonb({"sha256": row["pdf_sha256"], "recipient_download_once": True})),
            )
            audit_values = {"filename": row["filename"], "sha256": row["pdf_sha256"]}
    if expired:
        raise HTTPException(410, "El código de descarga venció y fue invalidado. Solicita una nueva emisión al propietario.")
    if invalid or pdf_bytes is None or audit_values is None:
        raise HTTPException(410, "Código inválido o ya utilizado. Solicita una nueva emisión al propietario.")
    return StreamingResponse(BytesIO(pdf_bytes), media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{audit_values["filename"]}"',
                 "Cache-Control": "no-store, private", "Pragma": "no-cache",
                 "X-Content-Type-Options": "nosniff", "X-DragonBase-Report-ID": report_id,
                 "X-DragonBase-Report-SHA256": audit_values["sha256"]})


@app.get("/report-access", response_class=HTMLResponse)
def report_access_page():
    access_file = APP_ROOT / "frontend" / "report-access.html"
    if not access_file.is_file():
        raise HTTPException(404, "Portal de acceso a documentos no instalado.")
    return HTMLResponse(access_file.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"})


@app.get("/api/v1/projects/{project_id}/activity", dependencies=[Depends(_project_admin)])
def project_activity(project_id: str):
    project = _project(project_id)
    with _project_db(project) as conn:
        rows = conn.execute("""
            SELECT schemaname AS schema, relname AS table,
                   n_live_tup AS estimated_rows, n_tup_ins AS inserted,
                   n_tup_upd AS updated, n_tup_del AS deleted
            FROM pg_stat_user_tables ORDER BY schemaname, relname
        """).fetchall()
    return jsonable_encoder({"items": rows})


from app.extended import build_router
app.include_router(build_router(__import__(__name__, fromlist=["*"])))
from app.tenancy import build_router as build_tenancy_router
app.include_router(build_tenancy_router(__import__(__name__, fromlist=["*"])))


@app.exception_handler(psycopg.Error)
async def postgres_exception_handler(_: Request, exc: psycopg.Error):
    return JSONResponse(status_code=400, content={"detail": f"Error PostgreSQL: {exc.__class__.__name__}"})


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=8765, reload=False)

-- DragonBase Native PostgreSQL 19 - control plane migration 001.
-- Ejecutar conectado a dragonbase_control como postgres.
-- Conserva las cinco tablas existentes y agrega los servicios de plataforma.

BEGIN;
CREATE SCHEMA IF NOT EXISTS control AUTHORIZATION postgres;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dragonbase_app') THEN
        CREATE ROLE dragonbase_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
    END IF;
END $$;
ALTER ROLE dragonbase_app WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;

-- Retirar los privilegios por defecto amplios configurados durante la prueba inicial.
-- Después se conceden permisos explícitos por tabla más abajo.
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA control
    REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM dragonbase_app;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA control
    REVOKE USAGE, SELECT, UPDATE ON SEQUENCES FROM dragonbase_app;

DO $$
BEGIN
    IF to_regclass('control.projects') IS NULL
       OR to_regclass('control.project_api_keys') IS NULL
       OR to_regclass('control.project_settings') IS NULL
       OR to_regclass('control.schema_migrations') IS NULL
       OR to_regclass('control.audit_logs') IS NULL THEN
        RAISE EXCEPTION 'Faltan tablas base de control. Ejecuta primero database/control_schema.sql como postgres.';
    END IF;
END $$;

ALTER TABLE control.project_api_keys
    ADD COLUMN IF NOT EXISTS scopes TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[];
ALTER TABLE control.schema_migrations
    ADD COLUMN IF NOT EXISTS sql_text TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'pending',
    ADD COLUMN IF NOT EXISTS created_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

CREATE TABLE IF NOT EXISTS control.auth_users (
    id UUID PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES control.projects(id) ON DELETE CASCADE,
    email TEXT NOT NULL,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    app_role TEXT NOT NULL DEFAULT 'authenticated',
    disabled BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(project_id, email)
);
CREATE INDEX IF NOT EXISTS auth_users_email_idx ON control.auth_users (project_id, lower(email));

CREATE TABLE IF NOT EXISTS control.auth_sessions (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES control.auth_users(id) ON DELETE CASCADE,
    project_id UUID NOT NULL REFERENCES control.projects(id) ON DELETE CASCADE,
    refresh_hash TEXT NOT NULL UNIQUE,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS auth_sessions_user_idx ON control.auth_sessions (project_id, user_id, expires_at);

CREATE TABLE IF NOT EXISTS control.storage_buckets (
    id UUID PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES control.projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    public BOOLEAN NOT NULL DEFAULT FALSE,
    max_file_size BIGINT NOT NULL,
    allowed_mime_types TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(project_id, name)
);

CREATE TABLE IF NOT EXISTS control.storage_objects (
    id UUID PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES control.projects(id) ON DELETE CASCADE,
    bucket TEXT NOT NULL,
    object_key TEXT NOT NULL,
    storage_path TEXT NOT NULL,
    owner_id UUID,
    content_type TEXT NOT NULL,
    size_bytes BIGINT NOT NULL CHECK (size_bytes >= 0),
    etag TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(project_id, bucket, object_key)
);
CREATE INDEX IF NOT EXISTS storage_objects_owner_idx ON control.storage_objects(project_id, bucket, owner_id);

CREATE TABLE IF NOT EXISTS control.realtime_tickets (
    jti UUID PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES control.projects(id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    used_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS control.webhooks (
    id UUID PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES control.projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    url TEXT NOT NULL,
    event TEXT NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(project_id, name)
);

GRANT CONNECT ON DATABASE dragonbase_control TO dragonbase_app;
GRANT USAGE ON SCHEMA control TO dragonbase_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON control.projects TO dragonbase_app;
GRANT SELECT, INSERT, UPDATE ON control.project_api_keys TO dragonbase_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON control.project_settings TO dragonbase_app;
GRANT SELECT, INSERT, UPDATE ON control.schema_migrations TO dragonbase_app;
GRANT SELECT, INSERT ON control.audit_logs TO dragonbase_app;
GRANT SELECT, INSERT, UPDATE ON control.auth_users TO dragonbase_app;
GRANT SELECT, INSERT, UPDATE ON control.auth_sessions TO dragonbase_app;
GRANT SELECT, INSERT, DELETE ON control.storage_buckets TO dragonbase_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON control.storage_objects TO dragonbase_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON control.realtime_tickets TO dragonbase_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON control.webhooks TO dragonbase_app;
GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA control TO dragonbase_app;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA control
    GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO dragonbase_app;

COMMIT;

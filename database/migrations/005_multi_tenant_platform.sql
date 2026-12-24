-- DragonBase multi-tenant identity, organizations, membership, MFA and abuse controls.
-- Apply once to dragonbase_control as postgres, after migrations 001-004.
-- Additive migration: does not delete, rewrite or reassign existing projects.
BEGIN;
CREATE SCHEMA IF NOT EXISTS control AUTHORIZATION postgres;

CREATE TABLE IF NOT EXISTS control.platform_users (
    id UUID PRIMARY KEY,
    email TEXT NOT NULL,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    email_verified_at TIMESTAMPTZ,
    mfa_secret_enc BYTEA,
    mfa_recovery_hashes TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    disabled BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (email),
    CHECK (email = lower(email)),
    CHECK (length(trim(display_name)) BETWEEN 1 AND 80)
);
CREATE INDEX IF NOT EXISTS platform_users_created_idx ON control.platform_users(created_at DESC);

CREATE TABLE IF NOT EXISTS control.platform_sessions (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES control.platform_users(id) ON DELETE CASCADE,
    refresh_hash TEXT NOT NULL UNIQUE,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS platform_sessions_user_idx ON control.platform_sessions(user_id, expires_at);

CREATE TABLE IF NOT EXISTS control.organizations (
    id UUID PRIMARY KEY,
    name TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 2 AND 120),
    slug TEXT NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
    owner_user_id UUID NOT NULL REFERENCES control.platform_users(id) ON DELETE RESTRICT,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','suspended','archived')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS organizations_owner_idx ON control.organizations(owner_user_id);

CREATE TABLE IF NOT EXISTS control.organization_memberships (
    id UUID PRIMARY KEY,
    organization_id UUID NOT NULL REFERENCES control.organizations(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES control.platform_users(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('owner','admin','developer','member','billing','reader')),
    invited_by UUID REFERENCES control.platform_users(id) ON DELETE SET NULL,
    joined_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (organization_id, user_id)
);
CREATE INDEX IF NOT EXISTS organization_memberships_user_idx ON control.organization_memberships(user_id, organization_id);
CREATE INDEX IF NOT EXISTS organization_memberships_org_idx ON control.organization_memberships(organization_id, role);

CREATE TABLE IF NOT EXISTS control.organization_invites (
    id UUID PRIMARY KEY,
    organization_id UUID NOT NULL REFERENCES control.organizations(id) ON DELETE CASCADE,
    email TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin','developer','member','billing','reader')),
    token_hash TEXT NOT NULL UNIQUE,
    invited_by UUID NOT NULL REFERENCES control.platform_users(id) ON DELETE RESTRICT,
    expires_at TIMESTAMPTZ NOT NULL,
    accepted_at TIMESTAMPTZ,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (email = lower(email))
);
CREATE INDEX IF NOT EXISTS organization_invites_email_idx ON control.organization_invites(email, expires_at);

CREATE TABLE IF NOT EXISTS control.platform_email_tokens (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES control.platform_users(id) ON DELETE CASCADE,
    purpose TEXT NOT NULL CHECK (purpose IN ('verify_email','password_reset')),
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS platform_email_tokens_user_idx ON control.platform_email_tokens(user_id, purpose, expires_at);

-- Persistent across Uvicorn workers/restarts. The key is a keyed digest, not a raw IP/email.
CREATE TABLE IF NOT EXISTS control.rate_limit_buckets (
    bucket_key TEXT PRIMARY KEY,
    hits INTEGER NOT NULL CHECK (hits > 0),
    expires_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS rate_limit_expiry_idx ON control.rate_limit_buckets(expires_at);

ALTER TABLE control.webhooks ADD COLUMN IF NOT EXISTS signing_secret_enc BYTEA;
-- Legacy registrations had no signing key and were never delivered by this release.
-- Keep their definitions, but require explicit re-creation/rotation before delivery.
UPDATE control.webhooks SET enabled=FALSE WHERE signing_secret_enc IS NULL;
ALTER TABLE control.realtime_tickets ADD COLUMN IF NOT EXISTS platform_user_id UUID REFERENCES control.platform_users(id) ON DELETE CASCADE;
ALTER TABLE control.realtime_tickets ADD COLUMN IF NOT EXISTS platform_session_id UUID REFERENCES control.platform_sessions(id) ON DELETE CASCADE;

ALTER TABLE control.projects
    ADD COLUMN IF NOT EXISTS organization_id UUID;
DO $$ BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'projects_organization_id_fkey'
          AND conrelid = 'control.projects'::regclass
    ) THEN
        ALTER TABLE control.projects
            ADD CONSTRAINT projects_organization_id_fkey
            FOREIGN KEY (organization_id) REFERENCES control.organizations(id) ON DELETE RESTRICT;
    END IF;
END $$;
CREATE INDEX IF NOT EXISTS projects_organization_idx ON control.projects(organization_id, created_at DESC);

-- Durable Webhook delivery queue. Existing webhook registrations remain unchanged.
CREATE TABLE IF NOT EXISTS control.webhook_deliveries (
    id UUID PRIMARY KEY,
    webhook_id UUID NOT NULL REFERENCES control.webhooks(id) ON DELETE CASCADE,
    project_id UUID NOT NULL REFERENCES control.projects(id) ON DELETE CASCADE,
    event_name TEXT NOT NULL,
    payload JSONB NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','processing','delivered','dead')),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    processing_at TIMESTAMPTZ,
    last_status_code INTEGER,
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    delivered_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS webhook_deliveries_ready_idx
    ON control.webhook_deliveries(status, next_attempt_at, created_at);

-- Safe interval scheduler: jobs emit named events to the durable webhook queue;
-- they do not execute arbitrary tenant-supplied code inside the API process.
CREATE TABLE IF NOT EXISTS control.scheduled_jobs (
    id UUID PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES control.projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 2 AND 80),
    event_name TEXT NOT NULL CHECK (length(trim(event_name)) BETWEEN 3 AND 100),
    interval_seconds INTEGER NOT NULL CHECK (interval_seconds BETWEEN 60 AND 31536000),
    payload JSONB NOT NULL DEFAULT '{}'::JSONB,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    next_run_at TIMESTAMPTZ NOT NULL,
    last_run_at TIMESTAMPTZ,
    created_by TEXT NOT NULL DEFAULT 'platform',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(project_id,name)
);
CREATE INDEX IF NOT EXISTS scheduled_jobs_due_idx ON control.scheduled_jobs(enabled,next_run_at);

CREATE TABLE IF NOT EXISTS control.scheduled_job_runs (
    id UUID PRIMARY KEY,
    job_id UUID NOT NULL REFERENCES control.scheduled_jobs(id) ON DELETE CASCADE,
    project_id UUID NOT NULL REFERENCES control.projects(id) ON DELETE CASCADE,
    event_name TEXT NOT NULL,
    delivery_count INTEGER NOT NULL DEFAULT 0,
    ran_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS scheduled_job_runs_job_idx ON control.scheduled_job_runs(job_id,ran_at DESC);

-- Principle of least privilege: DragonBase API role gets CRUD only on platform control tables.
GRANT USAGE ON SCHEMA control TO dragonbase_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON control.platform_users TO dragonbase_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON control.platform_sessions TO dragonbase_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON control.organizations TO dragonbase_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON control.organization_memberships TO dragonbase_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON control.organization_invites TO dragonbase_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON control.platform_email_tokens TO dragonbase_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON control.rate_limit_buckets TO dragonbase_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON control.webhook_deliveries TO dragonbase_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON control.scheduled_jobs TO dragonbase_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON control.scheduled_job_runs TO dragonbase_app;
COMMIT;

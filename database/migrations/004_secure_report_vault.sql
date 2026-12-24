-- DragonBase 0.9.3: encrypted PDF vault with owner verification and one-time recipient access.
-- Ejecutar conectado a dragonbase_control como postgres.
BEGIN;

CREATE TABLE IF NOT EXISTS control.report_vault (
    report_id UUID PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES control.projects(id) ON DELETE CASCADE,
    organization TEXT NOT NULL,
    report_title TEXT NOT NULL,
    period_label TEXT NOT NULL,
    owner_name TEXT NOT NULL,
    owner_email TEXT NOT NULL,
    recipient_email TEXT NOT NULL,
    classification TEXT NOT NULL CHECK (classification IN ('CONFIDENCIAL','INTERNO','PUBLICO')),
    filename TEXT NOT NULL,
    encrypted_pdf BYTEA NOT NULL,
    pdf_nonce BYTEA NOT NULL CHECK (octet_length(pdf_nonce) = 12),
    wrapped_pdf_password BYTEA,
    password_nonce BYTEA CHECK (password_nonce IS NULL OR octet_length(password_nonce) = 12),
    owner_code_hash TEXT,
    owner_code_expires_at TIMESTAMPTZ,
    owner_code_attempts INTEGER NOT NULL DEFAULT 0 CHECK (owner_code_attempts BETWEEN 0 AND 5),
    owner_verified_at TIMESTAMPTZ,
    access_key_hash TEXT,
    access_expires_at TIMESTAMPTZ,
    access_hours SMALLINT NOT NULL CHECK (access_hours IN (24,48)),
    access_redeemed_at TIMESTAMPTZ,
    status TEXT NOT NULL DEFAULT 'pending_owner_verification'
        CHECK (status IN ('pending_owner_verification','ready','redeemed','expired','revoked')),
    expires_at TIMESTAMPTZ NOT NULL,
    pdf_sha256 TEXT NOT NULL CHECK (pdf_sha256 ~ '^[0-9a-f]{64}$'),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS report_vault_project_created_idx
    ON control.report_vault(project_id, created_at DESC);
CREATE INDEX IF NOT EXISTS report_vault_pending_idx
    ON control.report_vault(status, owner_code_expires_at)
    WHERE status = 'pending_owner_verification';
CREATE INDEX IF NOT EXISTS report_vault_access_expiry_idx
    ON control.report_vault(access_expires_at)
    WHERE status = 'ready';

REVOKE ALL ON control.report_vault FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE, DELETE ON control.report_vault TO dragonbase_app;

COMMIT;

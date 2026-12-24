from __future__ import annotations

import importlib
import os
import sys
import types

import pytest

# The source-only review container does not ship psycopg. CI/Windows installs
# the real driver; this minimal import shim is used only for pure crypto tests.
if "psycopg" not in sys.modules:
    try:
        import psycopg  # noqa: F401
    except ModuleNotFoundError:
        fake = types.ModuleType("psycopg")
        fake.errors = types.SimpleNamespace(UniqueViolation=type("UniqueViolation", (Exception,), {}))
        sys.modules["psycopg"] = fake

from app import tenancy
from app.webhook_worker import _validate_public_https_url


def test_totp_code_validates_for_current_time_and_rejects_modified_code():
    secret = "JBSWY3DPEHPK3PXP"
    code = tenancy._totp(secret)
    assert len(code) == 6 and code.isdigit()
    assert tenancy._verify_totp(secret, code)
    assert not tenancy._verify_totp(secret, str((int(code) + 1) % 1_000_000).zfill(6))


def test_mfa_and_webhook_secret_encryption_are_authenticated(monkeypatch):
    monkeypatch.setenv("DRAGONBASE_JWT_SECRET", "unit-test-jwt-secret-" + "a" * 48)
    secret = "JBSWY3DPEHPK3PXP"
    encrypted = tenancy._encrypt_mfa_secret(secret)
    assert encrypted != secret.encode()
    assert tenancy._decrypt_mfa_secret(encrypted) == secret
    webhook_secret = "webhook-test-secret-" + "z" * 40
    encrypted_webhook = tenancy.encrypt_webhook_secret(webhook_secret)
    assert tenancy.decrypt_webhook_secret(encrypted_webhook) == webhook_secret
    tampered = bytearray(encrypted_webhook)
    tampered[-1] ^= 1
    with pytest.raises(Exception):
        tenancy.decrypt_webhook_secret(bytes(tampered))


def test_public_webhook_url_policy_rejects_plain_http_and_private_networks():
    with pytest.raises(ValueError):
        _validate_public_https_url("http://example.com/hook")
    with pytest.raises(ValueError):
        _validate_public_https_url("https://127.0.0.1/hook")
    with pytest.raises(ValueError):
        _validate_public_https_url("https://localhost/hook")
    with pytest.raises(ValueError):
        _validate_public_https_url("https://example.com:8443/hook")


def test_multi_tenant_migration_is_additive_and_bootstrapped_everywhere():
    root = __import__("pathlib").Path(__file__).resolve().parents[1]
    migration = (root / "database/migrations/005_multi_tenant_platform.sql").read_text(encoding="utf-8")
    for marker in (
        "CREATE TABLE IF NOT EXISTS control.platform_users",
        "CREATE TABLE IF NOT EXISTS control.organizations",
        "CREATE TABLE IF NOT EXISTS control.organization_memberships",
        "CREATE TABLE IF NOT EXISTS control.organization_invites",
        "CREATE TABLE IF NOT EXISTS control.platform_email_tokens",
        "CREATE TABLE IF NOT EXISTS control.rate_limit_buckets",
        "ALTER TABLE control.projects",
        "ALTER TABLE control.realtime_tickets",
        "CREATE TABLE IF NOT EXISTS control.webhook_deliveries",
        "CREATE TABLE IF NOT EXISTS control.scheduled_jobs",
        "CREATE TABLE IF NOT EXISTS control.scheduled_job_runs",
    ):
        assert marker in migration
    assert "DROP TABLE" not in migration.upper()
    assert "DELETE FROM control.projects" not in migration
    assert "005_multi_tenant_platform.sql" in (root / "scripts/bootstrap_ci.py").read_text(encoding="utf-8")
    assert "005_multi_tenant_platform.sql" in (root / "packaging/server/postgres-init/10-dragonbase-bootstrap.sh").read_text(encoding="utf-8")


def test_project_manager_roles_and_tenant_roles_are_explicit():
    assert tenancy.PROJECT_MANAGER_ROLES == {"owner", "admin", "developer"}
    assert tenancy.MANAGER_ROLES == {"owner", "admin"}
    assert "reader" in tenancy.ALLOWED_ROLES
    assert "owner" not in {"admin", "developer", "member", "billing", "reader"}

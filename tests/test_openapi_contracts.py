from __future__ import annotations

import pytest

psycopg = pytest.importorskip("psycopg", reason="OpenAPI contract import requires the runtime psycopg driver")
from app.main import app  # noqa: E402


def test_secure_report_payload_stays_a_direct_schema():
    spec = app.openapi()
    schema = spec["paths"]["/api/v1/projects/{project_id}/reports/secure/request"]["post"]["requestBody"]["content"]["application/json"]["schema"]
    assert schema == {"$ref": "#/components/schemas/SecureReportCreate"}
    fields = spec["components"]["schemas"]["SecureReportCreate"]["properties"]
    assert {"owner_name", "owner_email", "recipient_email", "report_title", "table_name"}.issubset(fields)


def test_multiuser_platform_endpoints_are_registered():
    paths = app.openapi()["paths"]
    required = {
        "/api/v1/ready",
        "/api/v1/platform/auth/register",
        "/api/v1/platform/auth/verify-email",
        "/api/v1/platform/auth/login",
        "/api/v1/platform/auth/refresh",
        "/api/v1/platform/auth/password-reset/request",
        "/api/v1/platform/organizations",
        "/api/v1/platform/organizations/{organization_id}/members",
        "/api/v1/platform/organizations/{organization_id}/invites",
        "/api/v1/platform/organizations/{organization_id}/projects",
        "/api/v1/platform/projects",
        "/api/v1/platform/projects/{project_id}/realtime/ticket",
        "/api/v1/projects/{project_id}/schedules",
    }
    assert required.issubset(paths)
    # The portal itself is a served page and intentionally excluded from OpenAPI.
    assert any(getattr(route, "path", None) == "/platform" for route in app.routes)

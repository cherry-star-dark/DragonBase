"""PostgreSQL integration test; uses a disposable database service in CI."""
from __future__ import annotations

import os
import uuid

import pytest


@pytest.fixture(scope="module")
def engine_client():
    required = ["DATABASE_URL", "DRAGONBASE_PROVISIONER_URL", "DRAGONBASE_ADMIN_KEY", "DRAGONBASE_ROLE_SECRET", "DRAGONBASE_JWT_SECRET", "DRAGONBASE_API_KEY_PEPPER"]
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        pytest.skip("Missing integration environment variables: " + ", ".join(missing))
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        yield client


def test_real_engine_auth_rls_storage_documentdb_and_migrations(engine_client, request, monkeypatch):
    client = engine_client
    admin_key = os.environ["DRAGONBASE_ADMIN_KEY"]
    admin_headers = {"X-DragonBase-Key": admin_key}

    health = client.get("/api/v1/health")
    assert health.status_code == 200, health.text
    assert health.json()["status"] == "online"

    project_response = client.post(
        "/api/v1/projects",
        headers=admin_headers,
        json={"name": "Integration " + uuid.uuid4().hex[:8]},
    )
    assert project_response.status_code == 201, project_response.text
    project = project_response.json()
    project_id = project["id"]
    project_deleted = False

    # Always clean up the disposable project, even if an assertion fails midway.
    # Avoid issuing a second DELETE after the explicit success-path cleanup.
    def cleanup_project():
        nonlocal project_deleted
        if project_deleted:
            return
        cleanup_response = client.delete(
            f"/api/v1/projects/{project_id}",
            headers=admin_headers,
            params={"confirm": project["name"]},
        )
        if cleanup_response.status_code not in (200, 404):
            raise AssertionError(
                f"No se pudo limpiar el proyecto temporal {project_id}: "
                f"{cleanup_response.status_code} {cleanup_response.text}"
            )
        project_deleted = True

    request.addfinalizer(cleanup_project)

    key_response = client.post(
        f"/api/v1/projects/{project_id}/api-keys",
        headers=admin_headers,
        json={"label": "Integration test", "kind": "public", "scopes": ["data:read", "data:write", "auth:signup", "auth:login", "storage:read", "storage:write", "realtime:connect", "reports:export"]},
    )
    assert key_response.status_code == 201, key_response.text
    api_key = key_response.json()["key"]
    client_headers = {"X-DragonBase-API-Key": api_key}

    # Use a syntactically accepted example domain; reserved .test is rejected by email-validator.
    alice_response = client.post(
        f"/api/v1/public/{project_id}/auth/signup",
        headers=client_headers,
        json={"email": "alice@example.com", "password": "DragonBase-Test-Password-1", "display_name": "Alice"},
    )
    assert alice_response.status_code == 201, alice_response.text
    alice = alice_response.json()
    alice_id = alice["user"]["id"]
    alice_headers = {**client_headers, "Authorization": f"Bearer {alice['access_token']}"}

    me = client.get("/api/v1/auth/me", headers={"Authorization": alice_headers["Authorization"]})
    assert me.status_code == 200, me.text

    table_name = "integration_private_notes"
    table_response = client.post(
        f"/api/v1/projects/{project_id}/tables",
        headers=admin_headers,
        json={
            "name": table_name,
            "schema": "public",
            "columns": [
                {"name": "owner_id", "type": "uuid", "nullable": False},
                {"name": "body", "type": "text", "nullable": False},
            ],
        },
    )
    assert table_response.status_code == 201, table_response.text

    # Newly created tables are deny-by-default for public runtime keys.
    denied_insert = client.post(
        f"/api/v1/public/{project_id}/data/public/{table_name}",
        headers=alice_headers,
        json={"values": {"owner_id": alice_id, "body": "must be denied before policy"}},
    )
    assert denied_insert.status_code == 403, denied_insert.text
    denied_rows = client.get(f"/api/v1/public/{project_id}/data/public/{table_name}", headers=alice_headers)
    assert denied_rows.status_code == 200 and denied_rows.json()["items"] == []

    policy = client.post(
        f"/api/v1/projects/{project_id}/rls",
        headers=admin_headers,
        json={"schema": "public", "table": table_name, "name": "owner_only", "command": "ALL", "mode": "owner", "owner_column": "owner_id"},
    )
    assert policy.status_code == 201, policy.text

    inserted = client.post(
        f"/api/v1/public/{project_id}/data/public/{table_name}",
        headers=alice_headers,
        json={"values": {"owner_id": alice_id, "body": "private row"}},
    )
    assert inserted.status_code == 201, inserted.text
    alice_rows = client.get(f"/api/v1/public/{project_id}/data/public/{table_name}", headers=alice_headers)
    assert alice_rows.status_code == 200, alice_rows.text
    assert len(alice_rows.json()["items"]) == 1

    # If an administrator changes RLS outside DragonBase, the public API must
    # fail closed instead of silently exposing a table with disabled RLS.
    from app.main import _project as get_project
    from app.main import _project_db
    project_record = get_project(project_id)
    with _project_db(project_record) as unsafe_conn:
        unsafe_conn.execute(f'ALTER TABLE public.{table_name} DISABLE ROW LEVEL SECURITY')
    unsafe_read = client.get(
        f"/api/v1/public/{project_id}/data/public/{table_name}", headers=alice_headers
    )
    assert unsafe_read.status_code == 503, unsafe_read.text
    with _project_db(project_record) as safe_conn:
        safe_conn.execute(f'ALTER TABLE public.{table_name} ENABLE ROW LEVEL SECURITY')
        safe_conn.execute(f'ALTER TABLE public.{table_name} FORCE ROW LEVEL SECURITY')

    # Service keys are server-only and receive the explicit service policy.
    service_response = client.post(
        f"/api/v1/projects/{project_id}/api-keys",
        headers=admin_headers,
        json={"label": "Integration service", "kind": "service", "scopes": ["data:read", "data:write", "auth:signup", "auth:login", "storage:read", "storage:write", "realtime:connect"]},
    )
    assert service_response.status_code == 201, service_response.text
    service_key = service_response.json()["key"]
    service_headers = {"X-DragonBase-API-Key": service_key}
    service_rows = client.get(f"/api/v1/public/{project_id}/data/public/{table_name}", headers=service_headers)
    assert service_rows.status_code == 200 and len(service_rows.json()["items"]) == 1

    public_realtime = client.post(
        f"/api/v1/public/{project_id}/realtime/ticket", headers=client_headers
    )
    assert public_realtime.status_code == 403, public_realtime.text
    service_realtime = client.post(
        f"/api/v1/public/{project_id}/realtime/ticket", headers=service_headers
    )
    assert service_realtime.status_code == 200, service_realtime.text

    bob_response = client.post(
        f"/api/v1/public/{project_id}/auth/signup",
        headers=client_headers,
        json={"email": "bob@example.com", "password": "DragonBase-Test-Password-2", "display_name": "Bob"},
    )
    assert bob_response.status_code == 201, bob_response.text
    bob = bob_response.json()
    bob_headers = {**client_headers, "Authorization": f"Bearer {bob['access_token']}"}
    bob_rows = client.get(f"/api/v1/public/{project_id}/data/public/{table_name}", headers=bob_headers)
    assert bob_rows.status_code == 200, bob_rows.text
    assert bob_rows.json()["items"] == [], "RLS must hide Alice's rows from Bob"

    bucket = client.post(
        f"/api/v1/projects/{project_id}/storage/buckets",
        headers=admin_headers,
        json={"name": "private-files", "public": False, "max_file_size": 1024 * 1024},
    )
    assert bucket.status_code == 201, bucket.text
    upload = client.put(
        f"/api/v1/public/{project_id}/storage/private-files/notes/alice.txt",
        headers=alice_headers,
        files={"file": ("alice.txt", b"private-storage-content", "text/plain")},
    )
    assert upload.status_code == 201, upload.text
    alice_objects = client.get(f"/api/v1/public/{project_id}/storage/private-files", headers=alice_headers)
    assert alice_objects.status_code == 200 and len(alice_objects.json()["items"]) == 1
    bob_objects = client.get(f"/api/v1/public/{project_id}/storage/private-files", headers=bob_headers)
    assert bob_objects.status_code == 200 and bob_objects.json()["items"] == []
    bob_download = client.get(f"/api/v1/public/{project_id}/storage/private-files/notes/alice.txt", headers=bob_headers)
    assert bob_download.status_code == 404
    alice_download = client.get(f"/api/v1/public/{project_id}/storage/private-files/notes/alice.txt", headers=alice_headers)
    assert alice_download.status_code == 200 and alice_download.content == b"private-storage-content"

    document_id = str(uuid.uuid4())
    doc_write = client.put(
        f"/api/v1/public/{project_id}/documents/profiles/{document_id}",
        headers=alice_headers,
        json={"data": {"theme": "dark", "product": "DragonBase"}},
    )
    assert doc_write.status_code == 200, doc_write.text
    doc_list = client.get(f"/api/v1/public/{project_id}/documents/profiles", headers=alice_headers)
    assert doc_list.status_code == 200 and len(doc_list.json()["items"]) == 1
    bob_doc_list = client.get(f"/api/v1/public/{project_id}/documents/profiles", headers=bob_headers)
    assert bob_doc_list.status_code == 200 and bob_doc_list.json()["items"] == []

    refresh = client.post(
        f"/api/v1/public/{project_id}/auth/refresh",
        headers=client_headers,
        json={"refresh_token": alice["refresh_token"]},
    )
    assert refresh.status_code == 200, refresh.text
    old_token_check = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {alice['access_token']}"})
    assert old_token_check.status_code == 401, "Old access token must be revoked during rotation"
    new_token_check = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {refresh.json()['access_token']}"})
    assert new_token_check.status_code == 200
    # Continue subsequent public API checks with the rotated access token.
    alice_headers["Authorization"] = f"Bearer {refresh.json()['access_token']}"

    # Immediate PDF export is disabled; secure reports require an owner email challenge.
    legacy_anonymous = client.post(
        f"/api/v1/public/{project_id}/reports/pdf", headers=client_headers,
        json={"organization": "Tenant QA", "report_title": "Informe anónimo", "period_label": "Prueba",
              "schema_name": "public", "table_name": table_name, "columns": ["owner_id", "body"]},
    )
    assert legacy_anonymous.status_code == 401, legacy_anonymous.text
    legacy_user = client.post(
        f"/api/v1/public/{project_id}/reports/pdf", headers=alice_headers,
        json={"organization": "Tenant QA", "report_title": "Informe inmediato", "period_label": "Prueba",
              "schema_name": "public", "table_name": table_name, "columns": ["owner_id", "body"]},
    )
    assert legacy_user.status_code == 410, legacy_user.text

    # Exercise the complete secure-release flow without sending real email in CI.
    import app.main as core
    delivered = []
    monkeypatch.setattr(core, "REPORT_MASTER_KEY_HEX", "ab" * 32)
    monkeypatch.setenv("DRAGONBASE_SMTP_HOST", "smtp.test.invalid")
    monkeypatch.setenv("DRAGONBASE_SMTP_FROM", "noreply@example.com")
    # Dummy CI credentials satisfy the configuration preflight. The email
    # sender is replaced below, so no network connection or real email occurs.
    monkeypatch.setenv("DRAGONBASE_SMTP_USER", "ci-test-user")
    monkeypatch.setenv("DRAGONBASE_SMTP_PASSWORD", "ci-test-password")
    monkeypatch.setattr(core, "_send_report_email", lambda to, subject, body: delivered.append((to, subject, body)))
    same_mailbox_payload = {
        "organization": "Tenant QA", "report_title": "Informe correo duplicado", "period_label": "Prueba",
        "owner_name": "Alice", "owner_email": "alice@example.com", "recipient_email": "alice@example.com",
        "recipient": "Dirección", "access_hours": 24, "classification": "CONFIDENCIAL",
        "schema_name": "public", "table_name": table_name, "columns": ["owner_id", "body"],
    }
    same_mailbox = client.post(
        f"/api/v1/public/{project_id}/reports/secure/request", headers=alice_headers, json=same_mailbox_payload
    )
    assert same_mailbox.status_code == 422, same_mailbox.text

    secure_payload = {
        "organization": "Tenant QA", "report_title": "Informe Alice protegido", "period_label": "Prueba",
        "owner_name": "Alice", "owner_email": "alice@example.com", "recipient_email": "bob@example.com",
        "recipient": "Dirección", "access_hours": 24, "classification": "CONFIDENCIAL",
        "schema_name": "public", "table_name": table_name, "columns": ["owner_id", "body"],
    }
    secure_request = client.post(
        f"/api/v1/public/{project_id}/reports/secure/request", headers=alice_headers, json=secure_payload
    )
    assert secure_request.status_code == 200, secure_request.text
    report_id = secure_request.json()["report_id"]
    assert delivered and delivered[0][0] == "alice@example.com"
    owner_code_match = __import__("re").search(r"Código de confirmación: ([0-9]{6})", delivered[0][2])
    assert owner_code_match
    owner_code = owner_code_match.group(1)
    verify = client.post(
        f"/api/v1/public/{project_id}/reports/secure/{report_id}/verify-owner",
        headers=alice_headers, json={"verification_code": owner_code},
    )
    assert verify.status_code == 200, verify.text
    recipient_mail = next(item for item in delivered if item[0] == "bob@example.com")
    access_code_match = __import__("re").search(r"Código de descarga de un solo uso: ([A-Za-z0-9_-]+)", recipient_mail[2])
    assert access_code_match
    access_code = access_code_match.group(1)
    owner_mail = [item for item in delivered if item[0] == "alice@example.com"][-1]
    password_match = __import__("re").search(r"Contraseña de apertura PDF \(AES-256\):\n([A-Za-z0-9_-]+)", owner_mail[2])
    assert password_match
    pdf_password = password_match.group(1)
    secure_download = client.post(
        f"/api/v1/public/reports/{report_id}/download", json={"access_code": access_code}
    )
    assert secure_download.status_code == 200, secure_download.text
    assert secure_download.content.startswith(b"%PDF")
    import hashlib
    assert hashlib.sha256(secure_download.content).hexdigest() == secure_download.headers["X-DragonBase-Report-SHA256"]
    assert hashlib.sha256(secure_download.content).hexdigest() in recipient_mail[2]
    from io import BytesIO
    from pypdf import PdfReader
    secure_reader = PdfReader(BytesIO(secure_download.content))
    assert secure_reader.is_encrypted
    assert secure_reader.decrypt("") == 0
    assert secure_reader.decrypt(pdf_password) == 1
    secure_pdf_text = "\n".join(page.extract_text() or "" for page in secure_reader.pages)
    assert report_id in secure_pdf_text, "El ID visible del documento debe coincidir con el identificador del vault."
    assert pdf_password not in secure_pdf_text, "La contraseña nunca debe imprimirse en el PDF."
    reused = client.post(
        f"/api/v1/public/reports/{report_id}/download", json={"access_code": access_code}
    )
    assert reused.status_code == 410, reused.text

    public_report_history = client.get(f"/api/v1/projects/{project_id}/reports/history", headers=admin_headers)
    assert public_report_history.status_code == 200, public_report_history.text
    report_rows = {item["metadata"]["title"]: item["metadata"]["rows_matched"] for item in public_report_history.json()["items"]}
    assert report_rows["Informe Alice protegido"] == 1, "RLS must restrict the generated secure report to Alice's rows."

    for forbidden_sql in (
        "DROP SCHEMA public CASCADE;",
        f"ALTER TABLE public.{table_name} DISABLE ROW LEVEL SECURITY;",
        f"ALTER TABLE public.{table_name} OWNER TO dragonbase_admin;",
    ):
        blocked = client.post(
            f"/api/v1/projects/{project_id}/sql/execute",
            headers=admin_headers,
            json={"query": forbidden_sql},
        )
        assert blocked.status_code == 403, f"SQL peligroso no bloqueado: {forbidden_sql} · {blocked.text}"

    rls_state = client.post(
        f"/api/v1/projects/{project_id}/sql/execute",
        headers=admin_headers,
        json={"query": f"SELECT c.relrowsecurity, c.relforcerowsecurity FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relname='{table_name}';"},
    )
    assert rls_state.status_code == 200 and rls_state.json()["rows"][0]["relrowsecurity"] is True
    assert rls_state.json()["rows"][0]["relforcerowsecurity"] is True

    # Admin immediate PDF endpoint is disabled in favor of the two-channel secure workflow.
    legacy_admin_report = client.post(
        f"/api/v1/projects/{project_id}/reports/pdf", headers=admin_headers,
        json={"organization": "DragonBase QA", "report_title": "Informe de aceptación",
              "period_label": "Prueba integral", "schema_name": "public", "table_name": table_name,
              "columns": ["owner_id", "body"]},
    )
    assert legacy_admin_report.status_code == 410, legacy_admin_report.text

    sql_created = client.post(
        f"/api/v1/projects/{project_id}/sql/execute",
        headers=admin_headers,
        json={"query": "CREATE TABLE public.integration_sql_default (id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY, body TEXT NOT NULL);"},
    )
    assert sql_created.status_code == 200, sql_created.text

    # Owner-executed views must not be exposed by the public CRUD surface.
    view_created = client.post(
        f"/api/v1/projects/{project_id}/sql/execute",
        headers=admin_headers,
        json={"query": f"CREATE VIEW public.integration_private_view AS SELECT * FROM public.{table_name};"},
    )
    assert view_created.status_code == 200, view_created.text
    public_view = client.get(
        f"/api/v1/public/{project_id}/data/public/integration_private_view",
        headers=alice_headers,
    )
    assert public_view.status_code == 403, public_view.text

    public_sql_insert = client.post(
        f"/api/v1/public/{project_id}/data/public/integration_sql_default",
        headers=alice_headers,
        json={"values": {"body": "denied without an explicit RLS policy"}},
    )
    assert public_sql_insert.status_code == 403, public_sql_insert.text

    migration_sql = "CREATE TABLE public.integration_migration_probe (id BIGINT PRIMARY KEY);"
    migration = client.post(
        f"/api/v1/projects/{project_id}/migrations",
        headers=admin_headers,
        json={"version": "integration-001", "name": "integration probe", "sql": migration_sql},
    )
    assert migration.status_code == 201, migration.text
    applied = client.post(
        f"/api/v1/projects/{project_id}/migrations/integration-001/apply",
        headers=admin_headers,
    )
    assert applied.status_code == 200, applied.text

    # Clean only tables created by this test; keep the engine's demo schema intact.
    cleanup_view = client.post(
        f"/api/v1/projects/{project_id}/sql/execute",
        headers=admin_headers,
        json={"query": "DROP VIEW IF EXISTS public.integration_private_view;"},
    )
    assert cleanup_view.status_code == 200, cleanup_view.text
    cleanup_tables = client.post(
        f"/api/v1/projects/{project_id}/sql/execute",
        headers=admin_headers,
        json={"query": f"DROP TABLE IF EXISTS public.{table_name}, public.integration_sql_default, public.integration_migration_probe;"},
    )
    assert cleanup_tables.status_code == 200, cleanup_tables.text

    deleted = client.delete(
        f"/api/v1/projects/{project_id}",
        headers=admin_headers,
        params={"confirm": project["name"]},
    )
    assert deleted.status_code == 200, deleted.text
    project_deleted = True


def test_platform_multi_tenant_accounts_mfa_invites_and_project_isolation(engine_client, monkeypatch, request):
    """Exercise the platform identity, organization boundary and Studio authorization."""
    import re
    from app import tenancy
    import app.main as core

    client = engine_client
    admin_headers = {"X-DragonBase-Key": os.environ["DRAGONBASE_ADMIN_KEY"]}
    delivered = []
    monkeypatch.setattr(core, "_send_report_email", lambda address, subject, body: delivered.append((address, subject, body)))

    def register_and_verify(email: str, name: str, password: str):
        response = client.post("/api/v1/platform/auth/register", json={
            "email": email, "password": password, "display_name": name,
        })
        assert response.status_code == 202, response.text
        message = delivered[-1][2]
        token_match = re.search(r"[#&]verify=([A-Za-z0-9_-]+)", message)
        assert token_match, message
        verified = client.post("/api/v1/platform/auth/verify-email", json={"token": token_match.group(1)})
        assert verified.status_code == 200, verified.text
        pair = verified.json()
        return pair, {"Authorization": f"Bearer {pair['access_token']}"}

    owner_pair, owner_headers = register_and_verify(
        "platform-owner@example.com", "Platform Owner", "DragonBase-Owner-Password-2026"
    )
    organization = client.post("/api/v1/platform/organizations", headers=owner_headers, json={"name": "Acme Tenant QA"})
    assert organization.status_code == 201, organization.text
    organization_id = organization.json()["id"]
    assert organization.json()["role"] == "owner"

    # Create a real project in the tenant. Cleanup always uses the original local admin key.
    project_response = client.post(
        f"/api/v1/platform/organizations/{organization_id}/projects",
        headers=owner_headers,
        json={"name": "Tenant Project " + uuid.uuid4().hex[:6]},
    )
    assert project_response.status_code == 201, project_response.text
    project = project_response.json()
    project_id = project["id"]
    deleted = False

    def cleanup_project():
        nonlocal deleted
        if deleted:
            return
        response = client.delete(f"/api/v1/projects/{project_id}", headers=admin_headers, params={"confirm": project["name"]})
        assert response.status_code in (200, 404), response.text
        deleted = True

    request.addfinalizer(cleanup_project)

    # Organization invite is email-bound and cannot be accepted by a different account.
    member_pair, member_headers = register_and_verify(
        "platform-member@example.com", "Platform Member", "DragonBase-Member-Password-2026"
    )
    invite = client.post(
        f"/api/v1/platform/organizations/{organization_id}/invites",
        headers=owner_headers,
        json={"email": "platform-member@example.com", "role": "reader"},
    )
    assert invite.status_code == 201, invite.text
    invite_token = re.search(r"[#&]invite=([A-Za-z0-9_-]+)", delivered[-1][2]).group(1)
    accepted = client.post("/api/v1/platform/organization-invites/accept", headers=member_headers, json={"token": invite_token})
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["organization_id"] == organization_id

    # A read-only membership cannot use Studio administration endpoints.
    denied = client.get(f"/api/v1/projects/{project_id}/tables", headers=member_headers)
    assert denied.status_code == 403, denied.text

    member_id = member_pair["user"]["id"]
    promoted = client.patch(
        f"/api/v1/platform/organizations/{organization_id}/members/{member_id}",
        headers=owner_headers,
        json={"role": "developer"},
    )
    assert promoted.status_code == 200, promoted.text
    allowed = client.get(f"/api/v1/projects/{project_id}/tables", headers=member_headers)
    assert allowed.status_code == 200, allowed.text

    # Organization developers receive a short-lived, one-use Realtime ticket.
    realtime_ticket = client.post(f"/api/v1/platform/projects/{project_id}/realtime/ticket", headers=member_headers)
    assert realtime_ticket.status_code == 200, realtime_ticket.text
    ticket = realtime_ticket.json()["ticket"]
    with client.websocket_connect(f"/api/v1/public/{project_id}/realtime?ticket={ticket}") as websocket:
        ready = websocket.receive_json()
        assert ready["type"] == "ready" and ready["project_id"] == project_id
    # The same ticket cannot be redeemed twice.
    with pytest.raises(Exception):
        with client.websocket_connect(f"/api/v1/public/{project_id}/realtime?ticket={ticket}") as websocket:
            websocket.receive_json()

    # Unrelated verified accounts cannot enumerate or administer another tenant's project.
    outsider_pair, outsider_headers = register_and_verify(
        "platform-outsider@example.com", "Platform Outsider", "DragonBase-Outsider-Password-2026"
    )
    outsider_access = client.get(f"/api/v1/projects/{project_id}/tables", headers=outsider_headers)
    assert outsider_access.status_code == 404, outsider_access.text
    global_list = client.get("/api/v1/projects", headers=owner_headers)
    assert global_list.status_code == 401, global_list.text

    # Webhook registration exposes a signing secret only once; reads never return it.
    webhook = client.post(
        f"/api/v1/projects/{project_id}/webhooks",
        headers=owner_headers,
        json={"name": "Tenant delivery test", "url": "https://8.8.8.8/hook", "event": "tenant.test", "enabled": False},
    )
    assert webhook.status_code == 201, webhook.text
    assert webhook.json().get("signing_secret")
    webhook_list = client.get(f"/api/v1/projects/{project_id}/webhooks", headers=owner_headers)
    assert webhook_list.status_code == 200, webhook_list.text
    assert all("signing_secret" not in item for item in webhook_list.json()["items"])
    webhook_id = webhook.json()["id"]
    rotated = client.post(f"/api/v1/projects/{project_id}/webhooks/{webhook_id}/rotate-secret", headers=owner_headers)
    assert rotated.status_code == 200 and rotated.json().get("signing_secret"), rotated.text

    # Persistent interval scheduler emits event envelopes into the webhook queue.
    schedule = client.post(f"/api/v1/projects/{project_id}/schedules", headers=owner_headers, json={
        "name": "Tenant daily event", "event": "tenant.daily", "interval_seconds": 86400,
        "payload": {"source": "integration-test"},
    })
    assert schedule.status_code == 201, schedule.text
    schedule_id = schedule.json()["id"]
    schedule_list = client.get(f"/api/v1/projects/{project_id}/schedules", headers=owner_headers)
    assert schedule_list.status_code == 200 and any(x["id"] == schedule_id for x in schedule_list.json()["items"])
    schedule_delete = client.delete(f"/api/v1/projects/{project_id}/schedules/{schedule_id}", headers=owner_headers)
    assert schedule_delete.status_code == 200, schedule_delete.text

    # MFA setup, TOTP enforcement and one-time recovery code consumption.
    start = client.post("/api/v1/platform/auth/mfa/start", headers=owner_headers)
    assert start.status_code == 200, start.text
    secret = start.json()["secret"]
    confirm = client.post("/api/v1/platform/auth/mfa/confirm", headers=owner_headers, json={"secret": secret, "code": tenancy._totp(secret)})
    assert confirm.status_code == 200, confirm.text
    recovery_code = confirm.json()["recovery_codes"][0]
    no_mfa = client.post("/api/v1/platform/auth/login", json={"email": "platform-owner@example.com", "password": "DragonBase-Owner-Password-2026"})
    assert no_mfa.status_code == 401, no_mfa.text
    recovery_login = client.post("/api/v1/platform/auth/login", json={"email": "platform-owner@example.com", "password": "DragonBase-Owner-Password-2026", "mfa_code": recovery_code})
    assert recovery_login.status_code == 200, recovery_login.text
    reused_recovery = client.post("/api/v1/platform/auth/login", json={"email": "platform-owner@example.com", "password": "DragonBase-Owner-Password-2026", "mfa_code": recovery_code})
    assert reused_recovery.status_code == 401, reused_recovery.text

    # Password reset is email-token based and revokes all existing platform sessions.
    reset_request = client.post("/api/v1/platform/auth/password-reset/request", json={"email": "platform-owner@example.com"})
    assert reset_request.status_code == 202, reset_request.text
    reset_token = re.search(r"[#&]reset=([A-Za-z0-9_-]+)", delivered[-1][2]).group(1)
    reset = client.post("/api/v1/platform/auth/password-reset/complete", json={"token": reset_token, "new_password": "DragonBase-Owner-Password-2027"})
    assert reset.status_code == 200, reset.text
    old_password = client.post("/api/v1/platform/auth/login", json={"email": "platform-owner@example.com", "password": "DragonBase-Owner-Password-2026", "mfa_code": tenancy._totp(secret)})
    assert old_password.status_code == 401, old_password.text
    new_password = client.post("/api/v1/platform/auth/login", json={"email": "platform-owner@example.com", "password": "DragonBase-Owner-Password-2027", "mfa_code": tenancy._totp(secret)})
    assert new_password.status_code == 200, new_password.text

    # Database-backed fixed-window throttling survives separate requests and is shared by workers.
    last_status = None
    for _ in range(11):
        limited = client.post("/api/v1/platform/auth/login", json={"email": "rate-limit@example.com", "password": "Incorrect-Password-2026"})
        last_status = limited.status_code
    assert last_status == 429


def test_platform_totp_window_and_password_secret_primitives():
    import time
    from app.tenancy import _totp, _verify_totp
    secret = "JBSWY3DPEHPK3PXP"
    current = int(time.time())
    code = _totp(secret, current)
    assert len(code) == 6 and code.isdigit()
    assert _verify_totp(secret, code)

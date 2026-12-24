from __future__ import annotations

from io import BytesIO

from pypdf import PdfReader
from pypdf.constants import UserAccessPermissions

from app.reporting import build_report_pdf


def test_branded_report_generates_encrypted_pdf():
    content = build_report_pdf(
        report_id="12345678-1234-5678-1234-567812345678",
        organization="Empresa de prueba",
        report_title="Informe del cuatrimestre",
        period_label="Segundo cuatrimestre 2026",
        recipient="Dirección General",
        classification="CONFIDENCIAL",
        project_name="DragonBase QA",
        database_name="db_dragonbase_qa",
        schema_name="public",
        table_name="resultados",
        columns=["id", "resultado", "total"],
        rows=[{"id": 1, "resultado": "Aprobado", "total": 125.50}],
        matched_rows=1,
        truncated=False,
        summary="Resumen de resultados del periodo.",
        date_filter_label="Sin filtro de fecha",
        logo_path="branding/dragonbase-emblem.png",
    )
    assert content.startswith(b"%PDF")
    assert len(content) > 5000
    reader = PdfReader(BytesIO(content))
    assert reader.is_encrypted, "El PDF debe incluir restricciones de permisos."
    assert reader.decrypt("") == 1, "El PDF debe abrir sin contraseña de usuario."
    permissions = reader.user_access_permissions
    assert permissions & UserAccessPermissions.PRINT
    assert not permissions & UserAccessPermissions.MODIFY
    assert not permissions & UserAccessPermissions.EXTRACT_TEXT_AND_GRAPHICS
    page_text = reader.pages[0].extract_text() or ""
    assert "CONFIDENCIAL" in page_text
    assert "Dirección General" in page_text


def test_branded_report_handles_empty_dataset():
    content = build_report_pdf(
        report_id="abcdef12-1234-5678-1234-567812345678",
        organization="",
        report_title="Informe sin filas",
        period_label="Ejercicio 2026",
        recipient="Administracion",
        classification="INTERNO",
        project_name="Proyecto QA",
        database_name="db_qa",
        schema_name="public",
        table_name="inventario",
        columns=["id", "nombre"],
        rows=[],
        matched_rows=0,
        truncated=False,
        logo_path="branding/dragonbase-emblem.png",
    )
    assert content.startswith(b"%PDF")


def test_secure_report_requires_a_real_pdf_password():
    secret = "dragonbase-secure-test-key-256-bits"
    content = build_report_pdf(
        report_id="44444444-1234-5678-1234-567812345678",
        organization="Empresa protegida",
        report_title="Informe confidencial",
        period_label="Ejercicio 2026",
        recipient="Propietario verificado",
        classification="CONFIDENCIAL",
        project_name="DragonBase QA",
        database_name="db_dragonbase_qa",
        schema_name="public",
        table_name="ventas",
        columns=["id", "total"],
        rows=[{"id": 1, "total": 250}],
        matched_rows=1,
        truncated=False,
        logo_path="branding/dragonbase-emblem.png",
        user_password=secret,
        secure_delivery=True,
    )
    reader = PdfReader(BytesIO(content))
    assert reader.is_encrypted
    assert reader.decrypt("") == 0
    assert reader.decrypt(secret) == 1
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "DOCUMENTO CIFRADO CON AES-256" in text
    assert "44444444-1234-5678-1234-567812345678" in text
    assert secret not in text, "La contraseña de apertura nunca debe imprimirse dentro del PDF."

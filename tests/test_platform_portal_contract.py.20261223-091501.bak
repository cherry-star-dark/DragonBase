from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_studio_menu_links_to_multiuser_portal():
    studio = (ROOT / "frontend" / "DragonBase.html").read_text(encoding="utf-8")
    assert 'href="/platform"' in studio
    assert "Portal multiusuario" in studio


def test_portal_exposes_account_organization_and_security_controls():
    portal = (ROOT / "frontend" / "platform.html").read_text(encoding="utf-8")
    for control in (
        'id="loginForm"',
        'id="registerForm"',
        'id="projectForm"',
        'id="inviteForm"',
        'id="mfaStart"',
    ):
        assert control in portal
    for endpoint in (
        "/platform/auth/login",
        "/platform/auth/register",
        "/platform/organizations",
        "/platform/organization-invites/accept",
        "/platform/auth/mfa/start",
    ):
        assert endpoint in portal


def test_server_serves_the_portal_route():
    main = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
    tenancy = (ROOT / "app" / "tenancy.py").read_text(encoding="utf-8")
    assert '@app.get("/platform"' in main
    assert "platform_html_file" in main
    assert "No se encontró el portal multiusuario" in tenancy

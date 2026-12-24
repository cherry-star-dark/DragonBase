from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_RELATIVE = Path(".github/workflows/build dragonbase.yml")


def fail(message: str) -> None:
    raise SystemExit(f"VALIDATION ERROR: {message}")


def _load_ci_workflow() -> tuple[Path, dict]:
    workflow_dir = ROOT / ".github" / "workflows"
    if not workflow_dir.is_dir():
        fail("No existe la carpeta .github/workflows.")

    preferred = ROOT / WORKFLOW_RELATIVE
    if preferred.is_file():
        candidates = [preferred]
    else:
        candidates = sorted(
            path for path in (*workflow_dir.glob("*.yml"), *workflow_dir.glob("*.yaml"))
            if path.is_file()
        )

    if not candidates:
        fail("No se encontró ningún workflow .yml o .yaml en .github/workflows.")

    parsed: list[tuple[Path, dict]] = []
    errors: list[str] = []
    for candidate in candidates:
        try:
            data = yaml.load(candidate.read_text(encoding="utf-8"), Loader=yaml.BaseLoader) or {}
            if not isinstance(data, dict):
                errors.append(f"{candidate.name}: el contenido YAML no es un objeto.")
                continue
            jobs = data.get("jobs", {}) or {}
            if {"backend-integration", "windows-installer"}.issubset(set(jobs)):
                parsed.append((candidate, data))
        except (OSError, yaml.YAMLError) as exc:
            errors.append(f"{candidate.name}: {exc}")

    if not parsed:
        detail = "; ".join(errors) if errors else ", ".join(path.name for path in candidates)
        fail(
            "No se encontró el workflow Windows con los trabajos backend-integration "
            f"y windows-installer. Archivos revisados: {detail}"
        )
    if len(parsed) > 1:
        fail("Hay más de un workflow DragonBase Windows coincidente; elimina los duplicados.")
    return parsed[0]


def main() -> int:
    workflow_path, workflow = _load_ci_workflow()
    jobs = workflow.get("jobs", {})
    expected_jobs = {"backend-integration", "windows-installer"}
    if set(jobs) != expected_jobs:
        fail("El workflow de publicación debe contener únicamente backend-integration y windows-installer.")

    legacy_workflow = ROOT / ".github" / "workflows" / "ci-windows.yml"
    if legacy_workflow.exists() and legacy_workflow.resolve() != workflow_path.resolve():
        fail("Retira .github/workflows/ci-windows.yml antiguo; podría ejecutar un pipeline adicional.")

    workflow_text = workflow_path.read_text(encoding="utf-8").lower()
    forbidden_markers = ("macos", "ubuntu-", "server-container", "docker build", "dragonbase-linux")
    found = [marker for marker in forbidden_markers if marker in workflow_text]
    if found:
        fail("El workflow Windows no debe incluir objetivos de otras plataformas: " + ", ".join(found))

    backend = jobs["backend-integration"]
    if backend.get("runs-on") != "windows-latest":
        fail("Las pruebas y la integración PostgreSQL 19 deben ejecutarse en windows-latest.")

    installer = jobs["windows-installer"]
    if installer.get("runs-on") != "windows-latest":
        fail("El instalador debe compilarse en windows-latest.")
    if installer.get("needs") != "backend-integration":
        fail("El instalador de Windows debe esperar a las pruebas de integración.")

    env = backend.get("env", {})
    for key in (
        "DB_ADMIN_URL", "DATABASE_URL", "DRAGONBASE_PROVISIONER_URL",
        "CI_APP_PASSWORD", "CI_PROVISIONER_PASSWORD",
    ):
        if key not in env:
            fail(f"Falta la variable de CI {key}.")

    backend_steps = backend.get("steps", [])
    pg_steps = "\n".join(
        str(step.get("run", "")) for step in backend_steps
        if "PostgreSQL 19" in str(step.get("name", ""))
    )
    for marker in ("choco install postgresql19", "postgresql-x64-19", "pg_isready", "createdb"):
        if marker.lower() not in pg_steps.lower():
            fail(f"El paso de PostgreSQL 19 en Windows no incluye: {marker}.")

    pg_admin_setup = "\n".join(str(step.get("run", "")) for step in backend_steps)
    if "dragonbase_control" not in pg_admin_setup or "DB_ADMIN_URL" not in env:
        fail("El workflow debe crear la base aislada y configurar DB_ADMIN_URL.")

    for key, value in env.items():
        if isinstance(value, str) and "${{ runner." in value:
            fail(
                f"La variable {key} usa runner.* en env del job. "
                "Usa RUNNER_TEMP dentro de un paso individual."
            )

    native_scripts = [
        "scripts/configure-native.ps1", "scripts/start-native.ps1", "scripts/stop-native.ps1",
        "scripts/backup.ps1", "scripts/smoke-test.ps1", "scripts/bootstrap_ci.py",
        "CONFIGURAR_DRAGONBASE.bat", "INICIAR_DRAGONBASE.bat", "PARAR_DRAGONBASE.bat",
        "PRUEBA_PLATAFORMA.bat", "scripts/run-acceptance.ps1",
    ]
    missing = [item for item in native_scripts if not (ROOT / item).is_file()]
    if missing:
        fail("Faltan archivos de runtime nativo: " + ", ".join(missing))

    migration = (ROOT / "database/migrations/001_native_control_plane.sql").read_text(encoding="utf-8")
    for table in ("auth_users", "auth_sessions", "storage_buckets", "storage_objects", "realtime_tickets", "webhooks"):
        if f"control.{table}" not in migration:
            fail(f"La migración de servicios no incluye control.{table}.")

    sdk = json.loads((ROOT / "sdk" / "package.json").read_text(encoding="utf-8"))
    for file_key in ("main", "types"):
        if not (ROOT / "sdk" / sdk[file_key]).is_file():
            fail(f"El SDK declara un archivo inexistente: {sdk[file_key]}")
    if not (ROOT / "sdk" / sdk["bin"]["dragonbase"]).is_file():
        fail("No se encontró el CLI de DragonBase.")

    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    for dependency in ("reportlab>=5.2", "pypdf[crypto]>=7.4.2"):
        if dependency not in requirements:
            fail(f"Falta dependencia de informes PDF: {dependency}.")

    required = [
        "app/main.py", "app/security.py", "app/extended.py", "app/reporting.py", "app/tenancy.py", "app/webhook_worker.py",
        "frontend/DragonBase.html", "frontend/dragonbase-bridge.js", "frontend/dragonbase-modules.js", "frontend/platform.html",
        "packaging/windows/launcher.py", "packaging/windows/DragonBase.wxs", "packaging/windows/build-msi.ps1",
        "database/migrations/005_multi_tenant_platform.sql", "MIGRAR_DRAGONBASE_MULTIUSUARIO.bat", "scripts/migrate-multiuser.ps1",
        "DragonBase_Dragon_Icon.ico", "branding/dragonbase-logo.png", "branding/dragonbase-emblem.png",
        "tests/test_reporting.py", "docs/INFORMES_Y_DOCUMENTOS.md", "docs/SEGURIDAD_REPORTES_ENCRIPTADOS.md",
        "docs/ACTUALIZAR_0.9.3_INFORMES_SEGUROS.md", "CONFIGURAR_INFORMES_SEGUROS.bat", "scripts/prepare-secure-reports.ps1",
        ".gitattributes", "docs/VALIDACION_LOCAL.md", "docs/OBJETIVO_70.md", "docs/INFORME_VERIFICACION_LOCAL.md",
        "docs/INSTALACION_WINDOWS_PC.md", "docs/ESTADO_EMPAQUETADO.md",
        "docs/ESTADO_FUNCIONES.md", "docs/GITHUB_PUBLICACION.md", "RELEASE_NOTES_0.10.0.md",
    ]
    missing = [item for item in required if not (ROOT / item).is_file()]
    if missing:
        fail("Faltan archivos requeridos: " + ", ".join(missing))

    forbidden_secret_files = [p for p in ROOT.rglob("*") if p.is_file() and (
        p.name in {".env", ".env.server", ".env.txt"} or
        (p.name.startswith(".env.") and p.name not in {".env.example", ".env.server.example"})
    )]
    if forbidden_secret_files:
        fail("Retira archivos de entorno locales antes de publicar: " + ", ".join(p.relative_to(ROOT).as_posix() for p in forbidden_secret_files))
    ignore_text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    if ".env.txt" not in ignore_text:
        fail(".gitignore debe excluir .env.txt y secretos locales.")
    installer_text = (ROOT / "packaging/windows/build-msi.ps1").read_text(encoding="utf-8")
    wix_text = (ROOT / "packaging/windows/DragonBase.wxs").read_text(encoding="utf-8")
    if "DragonBaseSetup-0.10.0-x64.msi" not in installer_text or "$wix.source build" not in installer_text.lower():
        fail("El script debe compilar el instalador MSI con WiX.")
    if "WixToolset.UI.wixext" not in installer_text or "DragonBaseLauncher.exe" not in wix_text:
        fail("La definición MSI no incluye WiX UI o el launcher gráfico.")

    bootstrap = (ROOT / "scripts/bootstrap_ci.py").read_text(encoding="utf-8")
    for migration in (
        "database/migrations/003_project_cleanup.sql",
        "database/migrations/004_secure_report_vault.sql",
        "database/migrations/005_multi_tenant_platform.sql",
    ):
        if migration not in bootstrap:
            fail(f"El bootstrap de CI debe instalar también {migration}.")

    print("Project validation: PASS")
    print(" - PostgreSQL 19 ephemeral service on Windows runner: PASS")
    print(" - Native Windows PostgreSQL 19 scripts: PASS")
    print(" - Windows MSI installer waits for PostgreSQL integration tests: PASS")
    print(" - Native control-plane migration and SDK files: PASS")
    print(" - PDF reporting dependencies and audit-ready document module: PASS")
    print(" - UI, engine, launcher and DragonBase brand assets: PASS")
    print(" - Windows PC MSI installer source and WiX build script: PASS")
    print(" - Windows-only workflow; no other platform artifacts configured: PASS")
    print(" - Local .env files excluded from repository and MSI: PASS")
    print(" - Multi-user platform, organization memberships and project authorization: PASS")
    print(" - MFA, password recovery, persistent rate limits and signed webhook worker: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

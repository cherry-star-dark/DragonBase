from __future__ import annotations

from pathlib import Path
import json
import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_native_postgresql_19_runtime_files_exist():
    required = [
        "scripts/configure-native.ps1",
        "scripts/start-native.ps1",
        "scripts/stop-native.ps1",
        "scripts/backup.ps1",
        "scripts/smoke-test.ps1",
        "CONFIGURAR_DRAGONBASE.bat",
        "INICIAR_DRAGONBASE.bat",
        "PARAR_DRAGONBASE.bat",
        "database/migrations/001_native_control_plane.sql",
        "database/migrations/005_multi_tenant_platform.sql",
        "app/tenancy.py",
        "app/webhook_worker.py",
        "frontend/platform.html",
        "scripts/migrate-multiuser.ps1",
        "MIGRAR_DRAGONBASE_MULTIUSUARIO.bat",
        "database/002_prepare_provisioner.sql",
    ]
    assert all((ROOT / item).is_file() for item in required)
    start_script = (ROOT / "scripts/start-native.ps1").read_text(encoding="utf-8")
    assert "postgresql-x64-19" in start_script
    assert "PostgreSQL\\19\\bin" in start_script
    assert "docker" not in start_script.lower()


def test_github_workflow_uses_windows_postgresql_19_and_gates_installer():
    data = yaml.load((ROOT / ".github/workflows/build dragonbase.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    assert set(data["jobs"]) == {"backend-integration", "windows-installer"}
    assert data["jobs"]["windows-installer"]["needs"] == "backend-integration"
    backend = data["jobs"]["backend-integration"]
    assert backend["runs-on"] == "windows-latest"
    assert "DRAGONBASE_PROVISIONER_URL" in backend["env"]
    pg_setup = "\n".join(step.get("run", "") for step in backend["steps"])
    assert "choco install postgresql19" in pg_setup
    assert "postgresql-x64-19" in pg_setup
    assert "pg_isready" in pg_setup and "createdb" in pg_setup
    assert backend["env"]["DB_ADMIN_URL"].startswith("postgresql://postgres:")


def test_sdk_metadata_points_to_existing_files():
    package = json.loads((ROOT / "sdk/package.json").read_text(encoding="utf-8"))
    assert (ROOT / "sdk" / package["main"]).is_file()
    assert (ROOT / "sdk" / package["types"]).is_file()
    assert (ROOT / "sdk" / package["bin"]["dragonbase"]).is_file()


def test_msi_packages_native_runtime_without_docker_compose():
    build = (ROOT / "packaging/windows/build-msi.ps1").read_text(encoding="utf-8")
    wxs = (ROOT / "packaging/windows/DragonBase.wxs").read_text(encoding="utf-8")
    assert "scripts" in build and "$runtimeFiles" in build
    assert "INICIAR_DRAGONBASE.bat" in build and "PARAR_DRAGONBASE.bat" in build
    start = (ROOT / "scripts/start-native.ps1").read_text(encoding="utf-8-sig")
    assert "$VenvDir = Join-Path $DataRoot '.venv'" in start
    assert "DragonBaseSetup-0.10.0-x64.msi" in build
    assert "WixToolset.UI.wixext" in build
    assert "DragonBaseLauncher.exe" in wxs
    assert "docker-compose.yml" not in build.lower()


def test_local_secret_files_are_ignored_and_not_packaged():
    assert not (ROOT / ".env").exists()
    assert not (ROOT / ".env.server").exists()
    assert not (ROOT / ".env.txt").exists()
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".env.txt" in ignore
    build = (ROOT / "packaging/windows/build-msi.ps1").read_text(encoding="utf-8")
    assert "Get-ChildItem $stage -Recurse -File -Filter '.env*'" in build
    assert ".env.example" in build


def test_project_runtime_roles_do_not_get_set_role_membership_from_provisioner():
    extended = (ROOT / "app/extended.py").read_text(encoding="utf-8")
    assert "PostgreSQL 16+ automatically grants a CREATEROLE creator" in extended
    assert "GRANT {} TO dragonbase_provisioner WITH ADMIN OPTION" not in extended


def test_app_role_migration_enforces_noinherit_and_no_bypassrls():
    migration = (ROOT / "database/migrations/001_native_control_plane.sql").read_text(encoding="utf-8")
    assert "NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS" in migration
    main = (ROOT / "app/main.py").read_text(encoding="utf-8")
    assert 'row["rolbypassrls"]' in main and 'row["rolinherit"]' in main


def test_acceptance_runner_loads_local_env_without_echoing_secrets():
    batch = ROOT / "PRUEBA_PLATAFORMA.bat"
    runner = ROOT / "scripts/run-acceptance.ps1"
    assert batch.is_file() and runner.is_file()
    source = runner.read_text(encoding="utf-8")
    assert "DATABASE_URL" in source
    assert "DRAGONBASE_PROVISIONER_URL" in source
    assert "tests/test_api_integration.py" in source
    assert "Write-Host $line" not in source


def test_python_315_runtime_is_explicit_and_dev_requirements_extend_runtime():
    start_script = (ROOT / "scripts/start-native.ps1").read_text(encoding="utf-8")
    assert "-3.15" in start_script
    assert "Invoke-NativeProcess" in start_script
    requirements = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
    assert "-r requirements.txt" in requirements
    assert "pytest" in requirements and "httpx" in requirements


def test_ci_workflow_is_windows_only():
    workflow_path = ROOT / ".github/workflows/build dragonbase.yml"
    workflow = yaml.load(workflow_path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    jobs = workflow["jobs"]
    text = workflow_path.read_text(encoding="utf-8").lower()
    assert set(jobs) == {"backend-integration", "windows-installer"}
    assert all(job.get("runs-on") == "windows-latest" for job in jobs.values())
    assert "macos" not in text and "ubuntu-" not in text and "linux" not in text
    assert "server-container" not in jobs and "docker build" not in text
    assert not (ROOT / ".github/workflows/ci-windows.yml").exists()


def test_legacy_server_bootstrap_is_not_in_active_release_workflow():
    workflow = yaml.load((ROOT / ".github/workflows/build dragonbase.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    assert "server-container" not in workflow["jobs"]
    assert not (ROOT / ".env.server").exists()


def test_windows_msi_declares_build_prerequisites_and_wix():
    build = (ROOT / "packaging/windows/build-msi.ps1").read_text(encoding="utf-8")
    wxs = (ROOT / "packaging/windows/DragonBase.wxs").read_text(encoding="utf-8")
    assert "-3.12" in build
    assert "pyinstaller" in build.lower()
    assert "$wix.source build" in build.lower()
    assert "WixToolset.UI.wixext" in build
    assert 'Version="0.10.0"' in wxs
    assert 'Scope="perMachine"' in wxs
    assert 'ProgramFiles64Folder' in wxs
    assert 'RegistryValue Root="HKLM"' in wxs


def test_ci_bootstrap_installs_project_cleanup_and_multiuser_migrations():
    source = (ROOT / "scripts/bootstrap_ci.py").read_text(encoding="utf-8")
    assert 'database/migrations/003_project_cleanup.sql' in source
    assert 'database/migrations/005_multi_tenant_platform.sql' in source


def test_ci_workflow_builds_only_the_windows_installer():
    workflow = yaml.load((ROOT / ".github/workflows/build dragonbase.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
    jobs = workflow["jobs"]
    assert set(jobs) == {"backend-integration", "windows-installer"}
    assert jobs["windows-installer"]["runs-on"] == "windows-latest"
    assert jobs["windows-installer"]["needs"] == "backend-integration"
    steps = jobs["windows-installer"]["steps"]
    upload_step = next(step for step in steps if str(step.get("uses", "")).startswith("actions/upload-artifact@"))
    upload = upload_step["with"]
    assert upload["name"] == "DragonBase-Windows-MSI-PG19"
    assert upload["path"].endswith("DragonBaseSetup-0.10.0-x64.msi")
    release_step = next(step for step in steps if step.get("name") == "Publish GitHub Release with MSI")
    assert release_step["if"].startswith("startsWith(github.ref")
    assert release_step["with"]["files"].endswith("DragonBaseSetup-0.10.0-x64.msi")


def test_multiuser_portal_and_project_authorization_are_integrated():
    tenancy = (ROOT / "app/tenancy.py").read_text(encoding="utf-8")
    main = (ROOT / "app/main.py").read_text(encoding="utf-8")
    bridge = (ROOT / "frontend/dragonbase-bridge.js").read_text(encoding="utf-8")
    assert "/api/v1/platform/auth/register" in tenancy
    assert "organization_memberships" in tenancy
    assert "authorize_project_admin" in main
    assert "platformToken" in bridge and "/platform/projects" in bridge
    assert '"/platform"' in main


def test_ci_workflow_runs_multiuser_security_tests_and_desktop_artifacts():
    workflow = yaml.safe_load((ROOT / ".github/workflows/build dragonbase.yml").read_text(encoding="utf-8"))
    backend = workflow["jobs"]["backend-integration"]
    assert "python -m pytest -q tests" in backend["steps"][-1]["run"]
    assert "testpaths = tests" in (ROOT / "pytest.ini").read_text(encoding="utf-8")
    installer_steps = workflow["jobs"]["windows-installer"]["steps"]
    upload = next(step for step in installer_steps if str(step.get("uses", "")).startswith("actions/upload-artifact@"))
    assert "DragonBaseSetup-0.10.0-x64.msi" in upload["with"]["path"]
    assert set(workflow["jobs"]) == {"backend-integration", "windows-installer"}

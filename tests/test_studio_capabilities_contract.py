from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def test_configuration_status_never_returns_secret_values():
    source = (ROOT / "app/main.py").read_text(encoding="utf-8")
    block = source.split('@app.get("/api/v1/configuration/status"', 1)[1].split("@app.get(\"/api/v1/engine\"", 1)[0]
    assert "Depends(_admin)" in block
    assert '"secrets_exposed": False' in block
    assert "configured" in block and "present(" in block
    assert "os.getenv(name" in block
    assert "password" not in block.lower() or '"DRAGONBASE_SMTP_PASSWORD"' in block


def test_sql_function_and_extension_pages_are_read_only_catalogs():
    api = (ROOT / "app/extended.py").read_text(encoding="utf-8")
    ui = (ROOT / "frontend/dragonbase-modules.js").read_text(encoding="utf-8")
    assert '"/api/v1/projects/{project_id}/functions"' in api
    assert '"/api/v1/projects/{project_id}/extensions"' in api
    assert "pg_proc" in api and "pg_extension" in api
    assert "read_only_catalog" in api and "install_enabled" in api
    assert "async function functionsPage()" in ui
    assert "async function extensionsPage()" in ui
    assert "window.dbRefreshSecrets" in ui


def test_storage_metrics_and_realtime_have_stale_dom_guards():
    ui = (ROOT / "frontend/dragonbase-modules.js").read_text(encoding="utf-8")
    bridge = (ROOT / "frontend/dragonbase-bridge.js").read_text(encoding="utf-8")
    assert "function storagePage()" in ui
    assert "if(!isLive(target)) return" in ui
    assert "realtimeGeneration" in ui and "isLive(eventsNode)" in ui
    assert "window.dbStopRealtime" in ui
    assert "AbortController" in bridge and "timeoutMs" in bridge


def test_metrics_endpoint_includes_per_table_statistics():
    api = (ROOT / "app/extended.py").read_text(encoding="utf-8")
    ui = (ROOT / "frontend/dragonbase-modules.js").read_text(encoding="utf-8")
    assert "table_stats" in api and "pg_total_relation_size" in api
    assert "async function metricsPage()" in ui and "size_pretty" in ui


def test_wix_manifest_is_well_formed_and_defines_per_machine_msi():
    wxs = ROOT / "packaging/windows/DragonBase.wxs"
    tree = ET.parse(wxs)
    root = tree.getroot()
    package = next(node for node in root if node.tag.endswith("Package"))
    assert package.attrib.get("Version") == "0.10.0"
    assert package.attrib.get("Scope") == "perMachine"
    assert "ProgramFiles64Folder" in wxs.read_text(encoding="utf-8")
    start_script = (ROOT / "scripts/start-native.ps1").read_text(encoding="utf-8-sig")
    assert "$VenvDir = Join-Path $DataRoot '.venv'" in start_script
    assert "FRONTEND_FILE=$FrontendValue" in start_script
    assert "SetEnvironmentVariable('FRONTEND_FILE'" in start_script
    assert package.attrib.get("Platform") == "x64"
    assert "DragonBaseLauncher.exe" in wxs.read_text(encoding="utf-8")


def test_release_package_has_no_machine_secrets_or_stale_archives():
    forbidden = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if path.name in {".env", ".env.txt", ".env.server", ".github.zip"}:
            forbidden.append(path.relative_to(ROOT).as_posix())
        if path.suffix.lower() == ".bak":
            forbidden.append(path.relative_to(ROOT).as_posix())
    assert not forbidden, forbidden

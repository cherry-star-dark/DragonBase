from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_activities_and_tests_menu_is_registered():
    studio = (ROOT / "frontend" / "DragonBase.html").read_text(encoding="utf-8")
    modules = (ROOT / "frontend" / "dragonbase-modules.js").read_text(encoding="utf-8")
    assert 'data-page="tests"' in studio
    assert "tests:['Actividades y pruebas'" in studio
    assert "tests:['Actividades y pruebas'" in modules
    assert "dbRunActivitiesTests" in modules


def test_diagnostics_are_read_only_and_record_local_history():
    modules = (ROOT / "frontend" / "dragonbase-modules.js").read_text(encoding="utf-8")
    assert "fetchDbJson('/api/v1/health')" in modules
    assert "fetchDbJson('/api/v1/ready')" in modules
    assert "fetch('/platform'" in modules
    assert "DB_TEST_HISTORY_KEY" in modules
    assert "method:'POST'" not in modules[modules.index("window.dbRunActivitiesTests") : modules.index("window.dbClearActivitiesTestHistory")]

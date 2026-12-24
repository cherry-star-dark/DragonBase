"""End-to-end smoke test against a local DragonBase PostgreSQL 19 instance.
Creates and removes only its own temporary project/database.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid

BASE = os.getenv("DRAGONBASE_URL", "http://127.0.0.1:8765")
KEY = os.getenv("DRAGONBASE_ADMIN_KEY", "")
if not KEY:
    raise SystemExit("Define DRAGONBASE_ADMIN_KEY antes de ejecutar la prueba.")


def call(path: str, method: str = "GET", body: dict | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"X-DragonBase-Key": KEY}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            payload = response.read().decode("utf-8")
            return json.loads(payload) if payload else {}
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"{method} {path} -> HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')}") from exc


health = call("/api/v1/health")
if health.get("status") != "online" or not str(health.get("postgresql", "")).startswith("19"):
    raise SystemExit(f"Se requiere PostgreSQL 19; recibido: {health}")
project = None
try:
    project = call("/api/v1/projects", "POST", {"name": "DragonBase Smoke " + uuid.uuid4().hex[:8]})
    project_id = project["id"]
    call(f"/api/v1/projects/{project_id}/tables", "POST", {
        "name": "smoke_probe", "schema": "public",
        "columns": [{"name": "note", "type": "text", "nullable": False}],
    })
    call(f"/api/v1/projects/{project_id}/sql/execute", "POST", {
        "query": "INSERT INTO public.smoke_probe (note) VALUES ('native-pg19-smoke') RETURNING id;"
    })
    selected = call(f"/api/v1/projects/{project_id}/sql/execute", "POST", {
        "query": "SELECT COUNT(*) AS total FROM public.smoke_probe WHERE note='native-pg19-smoke';"
    })
    assert int(selected["rows"][0]["total"]) == 1, selected
    print(json.dumps({"status": "PASS", "postgresql": health["postgresql"], "project": project["name"], "database": project["database_name"]}, ensure_ascii=False))
finally:
    if project:
        encoded_name = urllib.parse.quote(project["name"], safe="")
        call(f"/api/v1/projects/{project['id']}?confirm={encoded_name}", "DELETE")
        print("Proyecto temporal eliminado.")

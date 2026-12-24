"""Prepare an ephemeral PostgreSQL 19 database for DragonBase CI tests."""
from __future__ import annotations

import os
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]


def run_script(conn: psycopg.Connection, relative: str) -> None:
    source = (ROOT / relative).read_text(encoding="utf-8")
    # No parameters are passed: psycopg uses the simple-query path for this
    # trusted repository-owned migration file, allowing its BEGIN/COMMIT block.
    conn.execute(source, prepare=False)


def main() -> None:
    admin_url = os.environ["DB_ADMIN_URL"]
    app_password = os.environ["CI_APP_PASSWORD"]
    provisioner_password = os.environ["CI_PROVISIONER_PASSWORD"]

    with psycopg.connect(admin_url, autocommit=True) as conn:
        version = conn.execute("SHOW server_version_num").fetchone()[0]
        if int(version) < 190000:
            raise SystemExit(f"CI requiere PostgreSQL 19; se detectó server_version_num={version}.")
        run_script(conn, "database/control_schema.sql")
        run_script(conn, "database/migrations/001_native_control_plane.sql")
        run_script(conn, "database/002_prepare_provisioner.sql")
        run_script(conn, "database/migrations/003_project_cleanup.sql")
        run_script(conn, "database/migrations/004_secure_report_vault.sql")
        run_script(conn, "database/migrations/005_multi_tenant_platform.sql")
        conn.execute(
            sql.SQL("ALTER ROLE {} WITH PASSWORD {}").format(
                sql.Identifier("dragonbase_app"), sql.Literal(app_password)
            )
        )
        conn.execute(
            sql.SQL("ALTER ROLE {} WITH PASSWORD {}").format(
                sql.Identifier("dragonbase_provisioner"), sql.Literal(provisioner_password)
            )
        )
    print("DragonBase CI bootstrap: PostgreSQL 19 + control schema + app/provisioner roles: PASS")


if __name__ == "__main__":
    main()

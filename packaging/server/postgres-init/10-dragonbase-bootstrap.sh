#!/bin/sh
set -eu

: "${POSTGRES_USER:=postgres}"
: "${POSTGRES_DB:=dragonbase_control}"
: "${DB_APP_PASSWORD:?DB_APP_PASSWORD is required for the first database initialization}"
: "${DB_PROVISIONER_PASSWORD:?DB_PROVISIONER_PASSWORD is required for the first database initialization}"

DB_ROOT=/opt/dragonbase/database

# These scripts run only when the PostgreSQL data volume is empty.
psql --set ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  --file "$DB_ROOT/control_schema.sql"

psql --set ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  --file "$DB_ROOT/migrations/001_native_control_plane.sql"

psql --set ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  --file "$DB_ROOT/002_prepare_provisioner.sql"

psql --set ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  --file "$DB_ROOT/migrations/003_project_cleanup.sql"

# Passwords are psql-quoted variables; they are not interpolated into shell SQL.
psql --set ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  --set=app_password="$DB_APP_PASSWORD" \
  --set=provisioner_password="$DB_PROVISIONER_PASSWORD" <<'SQL'
ALTER ROLE dragonbase_app PASSWORD :'app_password';
ALTER ROLE dragonbase_provisioner PASSWORD :'provisioner_password';
SQL

echo "DragonBase PostgreSQL bootstrap completed for database ${POSTGRES_DB}."

psql --set ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --file "$DB_ROOT/migrations/004_secure_report_vault.sql"
psql --set ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --file "$DB_ROOT/migrations/005_multi_tenant_platform.sql"

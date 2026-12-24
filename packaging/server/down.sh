#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ENV_FILE="$ROOT/.env.server"
COMPOSE="$ROOT/packaging/server/compose.yaml"
[[ -f "$ENV_FILE" ]] || { echo "Falta .env.server." >&2; exit 2; }
# Intentionally omit --volumes: PostgreSQL and storage data must persist.
docker compose --env-file "$ENV_FILE" -f "$COMPOSE" down
echo "Contenedores detenidos. Volúmenes de datos conservados."

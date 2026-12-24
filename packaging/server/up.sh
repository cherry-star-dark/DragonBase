#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ENV_FILE="$ROOT/.env.server"
COMPOSE="$ROOT/packaging/server/compose.yaml"

[[ -f "$ENV_FILE" ]] || { echo "Falta .env.server. Ejecuta CONFIGURAR_DRAGONBASE_SERVER.sh." >&2; exit 2; }
command -v docker >/dev/null 2>&1 || { echo "Docker no está instalado." >&2; exit 2; }
docker compose version >/dev/null 2>&1 || { echo "Se requiere Docker Compose v2." >&2; exit 2; }

PROFILE_ARGS=()
if [[ "${1:-}" == "--https" ]]; then
  # shellcheck disable=SC1090
  set -a; source "$ENV_FILE"; set +a
  [[ "${DRAGONBASE_DOMAIN:-localhost}" != "localhost" ]] || { echo "Configura un dominio DNS real antes de activar HTTPS." >&2; exit 2; }
  PROFILE_ARGS+=(--profile https)
elif [[ -n "${1:-}" ]]; then
  echo "Uso: $0 [--https]" >&2; exit 2
fi

docker compose --env-file "$ENV_FILE" -f "$COMPOSE" "${PROFILE_ARGS[@]}" up -d --build
docker compose --env-file "$ENV_FILE" -f "$COMPOSE" "${PROFILE_ARGS[@]}" ps

echo "DragonBase local: http://127.0.0.1:8765"
if [[ "${#PROFILE_ARGS[@]}" -gt 0 ]]; then
  echo "DragonBase HTTPS: https://${DRAGONBASE_DOMAIN}"
fi

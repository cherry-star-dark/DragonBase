#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ENV_FILE="$ROOT/.env.server"
COMPOSE="$ROOT/packaging/server/compose.yaml"
[[ -f "$ENV_FILE" ]] || { echo "Falta .env.server." >&2; exit 2; }
FILE="${1:-}"
if [[ -z "$FILE" ]]; then
  echo "Uso: ./RESTAURAR_DRAGONBASE_SERVER.sh packaging/server/server-data/backups/archivo.sql.gz" >&2
  exit 2
fi
[[ -f "$FILE" ]] || { echo "No existe el respaldo: $FILE" >&2; exit 2; }
gzip -t "$FILE"
echo "ADVERTENCIA: un respaldo pg_dumpall con --clean reemplaza objetos del clúster, roles y bases de datos."
read -r -p "Escribe RESTAURAR para detener la API y continuar: " CONFIRM
[[ "$CONFIRM" == "RESTAURAR" ]] || { echo "Restauración cancelada."; exit 1; }

docker compose --env-file "$ENV_FILE" -f "$COMPOSE" stop dragonbase
set +e
gzip -dc "$FILE" | docker compose --env-file "$ENV_FILE" -f "$COMPOSE" exec -T db psql --username postgres --dbname postgres
RESULT=$?
set -e
docker compose --env-file "$ENV_FILE" -f "$COMPOSE" start dragonbase
if [[ "$RESULT" -ne 0 ]]; then
  echo "La restauración devolvió código $RESULT. Revisa los logs antes de volver a iniciar operaciones." >&2
  exit "$RESULT"
fi
echo "Restauración finalizada. Verifica los proyectos y ejecuta las pruebas de aceptación."

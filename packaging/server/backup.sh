#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ENV_FILE="$ROOT/.env.server"
COMPOSE="$ROOT/packaging/server/compose.yaml"
BACKUP_DIR="$ROOT/packaging/server/server-data/backups"
[[ -f "$ENV_FILE" ]] || { echo "Falta .env.server." >&2; exit 2; }
mkdir -p "$BACKUP_DIR"
chmod 750 "$BACKUP_DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="$BACKUP_DIR/dragonbase-cluster-${STAMP}.sql.gz"
TMP="${OUT}.tmp"
umask 077
trap 'rm -f "$TMP"' EXIT

docker compose --env-file "$ENV_FILE" -f "$COMPOSE" exec -T db \
  pg_dumpall --username postgres --clean --if-exists | gzip -9 > "$TMP"
mv "$TMP" "$OUT"
trap - EXIT
chmod 600 "$OUT"
echo "Respaldo creado: $OUT"
echo "Es un respaldo de clúster: incluye roles, bases y hashes de contraseñas. Almacénalo cifrado y fuera del servidor."

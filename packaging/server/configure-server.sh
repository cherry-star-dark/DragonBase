#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ENV_FILE="$ROOT/.env.server"

for tool in openssl docker; do
  command -v "$tool" >/dev/null 2>&1 || { echo "Falta el comando requerido: $tool" >&2; exit 1; }
done
docker compose version >/dev/null 2>&1 || { echo "Se requiere Docker Compose v2 (docker compose)." >&2; exit 1; }

if [[ -e "$ENV_FILE" ]]; then
  echo "Ya existe $ENV_FILE. No se sobrescribirá para proteger los secretos actuales." >&2
  exit 2
fi

read -r -p "Dominio DNS para el servidor (vacío = solo acceso local): " DOMAIN
DOMAIN="${DOMAIN,,}"
if [[ -z "$DOMAIN" ]]; then
  DOMAIN="localhost"
  ACME_EMAIL="admin@localhost"
  CORS="http://127.0.0.1:8765,http://localhost:8765"
else
  if [[ ! "$DOMAIN" =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$ ]]; then
    echo "El dominio no parece ser un nombre DNS válido." >&2
    exit 2
  fi
  read -r -p "Correo para notificaciones del certificado TLS: " ACME_EMAIL
  if [[ ! "$ACME_EMAIL" =~ ^[^[:space:]@]+@[^[:space:]@]+\.[^[:space:]@]+$ ]]; then
    echo "El correo no parece válido." >&2
    exit 2
  fi
  CORS="https://${DOMAIN}"
fi

secret() { openssl rand -hex 32; }
umask 077
cat > "$ENV_FILE" <<ENV
POSTGRES_PASSWORD=$(secret)
DB_APP_PASSWORD=$(secret)
DB_PROVISIONER_PASSWORD=$(secret)
DRAGONBASE_ADMIN_KEY=$(secret)
DRAGONBASE_ROLE_SECRET=$(secret)
DRAGONBASE_JWT_SECRET=$(secret)
DRAGONBASE_API_KEY_PEPPER=$(secret)
DRAGONBASE_REPORT_MASTER_KEY=$(secret)
DRAGONBASE_PUBLIC_URL=$([[ "$DOMAIN" == "localhost" ]] && echo "http://127.0.0.1:8765" || echo "https://${DOMAIN}")
DRAGONBASE_ENV=$([[ "$DOMAIN" == "localhost" ]] && echo "local" || echo "production")
DRAGONBASE_ALLOWED_HOSTS=${DOMAIN},localhost,127.0.0.1
DRAGONBASE_SMTP_HOST=
DRAGONBASE_SMTP_PORT=587
DRAGONBASE_SMTP_USER=
DRAGONBASE_SMTP_PASSWORD=
DRAGONBASE_SMTP_FROM=
DRAGONBASE_SMTP_SSL=false
DRAGONBASE_SQL_TIMEOUT_MS=15000
DRAGONBASE_MAX_ROWS=500
DRAGONBASE_MAX_UPLOAD_BYTES=26214400
DRAGONBASE_DOMAIN=${DOMAIN}
ACME_EMAIL=${ACME_EMAIL}
DRAGONBASE_CORS_ORIGINS=${CORS}
ENV
chmod 600 "$ENV_FILE"
mkdir -p "$ROOT/packaging/server/server-data/backups"
chmod 755 "$ROOT/packaging/server/server-data" "$ROOT/packaging/server/server-data/backups"

docker compose --env-file "$ENV_FILE" -f "$ROOT/packaging/server/compose.yaml" config --quiet

echo "Configuración creada en .env.server con permisos 600."
echo "Los secretos no se mostrarán. No subas .env.server a GitHub."
if [[ "$DOMAIN" == "localhost" ]]; then
  echo "Modo local: usa ./INICIAR_DRAGONBASE_SERVER.sh y abre http://127.0.0.1:8765"
else
  echo "Modo servidor: apunta el DNS a este equipo y abre TCP 80/443 para Caddy."
  echo "Después inicia con: ./INICIAR_DRAGONBASE_SERVER.sh --https"
fi

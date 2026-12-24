# DragonBase Platform — Multiusuario y aislamiento por organización

## Componentes incorporados

- Identidad de plataforma separada de las cuentas Auth por proyecto.
- Verificación de correo con token aleatorio almacenado como hash.
- Sesiones de acceso JWT cortas y refresh token rotatorio almacenado como hash.
- Recuperación de contraseña por correo; al completar se revocan todas las sesiones.
- MFA TOTP opcional con secreto cifrado AES-GCM y códigos de recuperación de un solo uso.
- Organizaciones y membresías con roles `owner`, `admin`, `developer`, `member`, `billing`, `reader`.
- Invitaciones vinculadas al correo, con token hash y vencimiento de siete días.
- `control.projects.organization_id` vincula cada nuevo proyecto a su organización.
- Los endpoints de proyecto aceptan la llave local o un JWT de plataforma validado contra la membresía del proyecto.
- La llave administrativa global mantiene acceso a operaciones de clúster; no se entrega a los usuarios de organización.
- Rate limit persistente en PostgreSQL para registro, login, recuperación e invitaciones.
- Tickets Realtime de un solo uso para roles owner/admin/developer y validación de sesión/membresía al conectarse.
- Webhooks HTTPS con secreto de firma cifrado, cola persistente, HMAC-SHA256, reintentos y estado de entregas.

## Migración

La migración `database/migrations/005_multi_tenant_platform.sql` es aditiva. No elimina ni reasigna proyectos existentes. Los proyectos con `organization_id IS NULL` permanecen accesibles únicamente mediante `DRAGONBASE_ADMIN_KEY` hasta que su propietario los asigne explícitamente a una organización mediante una operación administrativa futura.

En Windows, desde la carpeta raíz del proyecto, con PostgreSQL 19 activo y el usuario postgres autorizado:

```powershell
psql -U postgres -d dragonbase_control -v ON_ERROR_STOP=1 -f .\database\migrations_multi_tenant_platform.sql
```

Las instrucciones de contenedores de versiones anteriores no forman parte de la entrega actual de escritorio Windows. Para esta entrega aplica la migración desde el procedimiento local documentado para PostgreSQL 19.

## Alta de usuarios

1. Abre `https://TU-DOMINIO/platform`.
2. Registra una cuenta con contraseña de al menos 12 caracteres.
3. Abre el enlace de verificación enviado por SMTP.
4. Inicia sesión y crea una organización.
5. Crea proyectos independientes dentro de esa organización.
6. Invita compañeros indicando su rol. Deben verificar su cuenta con el mismo correo invitado.
7. Usa **Abrir DragonBase Studio** para administrar los proyectos con el JWT de plataforma.

Los roles `owner`, `admin` y `developer` pueden administrar un proyecto de su organización. Los demás roles no reciben acceso a las rutas administrativas del Studio; pueden trabajar mediante las API Keys de proyecto y las reglas de Auth/RLS configuradas para su aplicación.

## Endpoints

- `POST /api/v1/platform/auth/register`
- `POST /api/v1/platform/auth/verify-email`
- `POST /api/v1/platform/auth/login`
- `POST /api/v1/platform/auth/refresh`
- `POST /api/v1/platform/auth/logout`
- `POST /api/v1/platform/auth/password-reset/request`
- `POST /api/v1/platform/auth/password-reset/complete`
- `POST /api/v1/platform/auth/mfa/start`, `/confirm`, `/disable`
- `GET/POST /api/v1/platform/organizations`
- `GET /api/v1/platform/organizations/{id}/members`
- `POST /api/v1/platform/organizations/{id}/invites`
- `POST /api/v1/platform/organization-invites/accept`
- `PATCH/DELETE /api/v1/platform/organizations/{id}/members/{user_id}`
- `GET/POST /api/v1/platform/organizations/{id}/projects`
- `GET /api/v1/platform/projects`
- `POST /api/v1/platform/projects/{project_id}/realtime/ticket`

## Seguridad y límites

- Nunca publiques `.env`, `.env.txt`, `.env.server`, llaves ni grabaciones que muestren OTP/tokens.
- Configura HTTPS, `DRAGONBASE_ENV=production`, `DRAGONBASE_CORS_ORIGINS` exactos y `DRAGONBASE_ALLOWED_HOSTS` explícitos.
- La llave global se conserva solo para tareas de plataforma/cluster. No se debe compartir con empleados ni clientes.
- MFA es opcional por usuario; para una política corporativa puede requerirse en una siguiente versión mediante una regla de organización.
- Los tickets Realtime son solo para owner/admin/developer; los permisos públicos de datos se siguen aplicando por API Keys/RLS.
- La cola webhook entrega solo a HTTPS público, no sigue redirecciones y firma el cuerpo exacto con `X-DragonBase-Signature: sha256=...`. El consumidor debe verificar HMAC y tolerar reintentos duplicados usando `delivery_id` como clave idempotente.
- Un servidor de un solo nodo no es alta disponibilidad. Configura backups externos cifrados, monitoreo y pruebas de restauración antes de datos productivos críticos.

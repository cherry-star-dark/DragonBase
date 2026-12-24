# DragonBase 0.9.3 — Entrega de plataforma multiusuario

Esta entrega conserva el código fuente y los módulos originales de DragonBase Native PostgreSQL 19. Integra el portal de organizaciones y los controles multiusuario en la misma aplicación; no reemplaza el motor, la UI original, las rutas existentes ni los informes seguros.

## Puesta en marcha en Windows

1. Conserva el respaldo de tu carpeta de DragonBase y no sustituyas el `.env` local.
2. Extrae el ZIP sobre la carpeta de código existente. El archivo no incluye `.env.txt`, `.env`, `.env.server`, `.venv`, `storage` ni `backups`.
3. Con PostgreSQL 19 activo, ejecuta `MIGRAR_DRAGONBASE_MULTIUSUARIO.bat` una vez. Requiere la contraseña del superusuario `postgres`; la migración 005 es aditiva y no borra ni reasigna proyectos.
4. Inicia con `INICIAR_DRAGONBASE.bat`.
5. Abre `http://127.0.0.1:8765/platform`, registra una cuenta, verifica el correo, crea una organización e inicia sesión.
6. Crea proyectos desde Platform y abre el Studio con el botón correspondiente. Invita a otros usuarios por correo y asigna sus roles.

Los proyectos existentes que conserven `organization_id IS NULL` no se asignan automáticamente a ninguna organización. Continúan accesibles mediante la llave administrativa local hasta su asignación explícita posterior.

## Capacidades integradas

- Identidad de plataforma con verificación de correo, JWT de acceso de corta duración, refresh rotatorio y cierre/revocación de sesiones.
- Recuperación de contraseña por correo y revocación de todas las sesiones al restablecerla.
- MFA TOTP opcional, secreto cifrado AES-GCM y códigos de recuperación de un solo uso.
- Organizaciones, membresías, invitaciones vinculadas al correo y roles owner/admin/developer/member/billing/reader.
- Autorización de rutas administrativas de proyecto mediante membresía organizacional; la llave global se conserva para administración local/de clúster.
- Rate limits persistidos en PostgreSQL.
- Realtime con tickets de un solo uso, sesión y membresía verificadas; en conexiones de plataforma se vuelve a validar la autorización periódicamente.
- Webhooks HTTPS con secretos cifrados, HMAC-SHA256, DNS público fijado al socket, sin redirecciones, cola persistente, reintentos y ledger de entregas.
- Scheduler por intervalos persistido en PostgreSQL que genera eventos para la cola de webhooks; no ejecuta scripts de usuario.
- Endpoint `/api/v1/ready`, headers de seguridad, TrustedHost, guardas de configuración de producción, Caddy/HTTPS y Compose.
- Workflow CI instala la migración 005 y ejecuta las pruebas de integración en PostgreSQL 19.

## Validación de esta entrega

Se incluyen pruebas de utilidades criptográficas, validación de URL de webhooks, configuración del proyecto, contrato OpenAPI y pruebas de integración con PostgreSQL 19 para registro/verificación, organizaciones, invitaciones, límites de roles, aislamiento de proyectos, Realtime, webhooks, scheduler, MFA, recuperación de contraseña y rate limiting.

El entorno de empaquetado no tiene una instancia PostgreSQL 19 disponible; por ello las pruebas de integración que necesitan esa base no se marcan como ejecutadas localmente. El workflow `.github/workflows/ci-windows.yml` prepara PostgreSQL 19 efímero y las ejecuta en CI. No se declara certificación de producción ni alta disponibilidad por el hecho de compilar.

## Límites explícitos

- Edge Functions con ejecución arbitraria aislada no se incluyen.
- Push Notifications requiere integrar un proveedor y sus credenciales.
- El scheduler de esta entrega es por intervalos, no un cron avanzado.
- El despliegue Server es self-hosted de un nodo, no hosting administrado ni alta disponibilidad.
- La puesta en producción exige dominio HTTPS, `DRAGONBASE_ENV=production`, CORS/hosts explícitos, backups externos cifrados, monitoreo, restauración probada y revisión de seguridad independiente.

Nunca publiques `.env.txt`, `.env`, `.env.server`, llaves, OTP ni grabaciones con códigos de acceso.

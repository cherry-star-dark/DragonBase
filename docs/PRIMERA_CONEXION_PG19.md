# Primera conexión de DragonBase a PostgreSQL 19 (Windows)

Esta guía adapta la base `dragonbase_control` que ya existe. No elimina las cinco tablas iniciales ni requiere Docker Desktop.

## 0. Requisitos

- PostgreSQL 19 x64 instalado y el servicio `postgresql-x64-19` en ejecución.
- Puerto local `5432`.
- Python 3.15 x64 disponible con Python Install Manager (`py -3.15 --version`).
- Extraer la carpeta del proyecto en una ubicación permanente, por ejemplo `C:\DragonBase`.

## 1. Aplicar la migración del plano de control

Abre SQL Shell (psql) y conecta como `postgres`. Ejecuta estas líneas, sustituyendo la ruta de ejemplo por la carpeta donde extrajiste el proyecto:

```text
\c dragonbase_control postgres
\i 'C:/DragonBase/database/migrations/001_native_control_plane.sql'
\i 'C:/DragonBase/database/migrations/003_project_cleanup.sql'
```

La migración conserva `control.projects`, `control.project_api_keys`, `control.project_settings`, `control.schema_migrations` y `control.audit_logs`; agrega columnas y los módulos de Auth, Storage, Realtime y Webhooks. También establece `dragonbase_app` como NOINHERIT/NOBYPASSRLS y aplica permisos explícitos.

No ejecutes `database/control_schema.sql` en tu base existente. Ese archivo es para una instalación completamente nueva. Para instalaciones existentes, aplica también `database/migrations/003_project_cleanup.sql` en `dragonbase_control` como `postgres` antes de iniciar la API; la migración incorpora la rutina acotada de limpieza de metadatos.

## 2. Crear el usuario de aprovisionamiento

En la misma sesión de psql ejecuta:

```text
\c postgres postgres
\i 'C:/DragonBase/database/002_prepare_provisioner.sql'
\password dragonbase_provisioner
```

Introduce la contraseña dos veces y guárdala en un lugar privado. No la envíes por chat ni la subas a GitHub.

Este usuario separado puede crear bases y roles de proyecto; no es superusuario. `dragonbase_app` sigue siendo el usuario de operaciones normales.

## 3. Configurar los secretos locales

Desde la carpeta extraída, ejecuta `CONFIGURAR_DRAGONBASE.bat`.

Introduce las contraseñas de `dragonbase_app` y `dragonbase_provisioner`. El script valida las cuentas y guarda las cadenas de conexión y llaves locales en `%LOCALAPPDATA%\DragonBase\.env`, fuera del repositorio.

No compartas ese archivo ni sus claves.

## 4. Iniciar y abrir el Studio

Ejecuta `INICIAR_DRAGONBASE.bat`. En la primera ejecución se crea un entorno Python e instala las dependencias; se requiere Internet solo para esa instalación inicial.

Cuando la API informe que está en línea, abre `http://127.0.0.1:8765`, pulsa **Conectar** y pega la llave que muestra `VER_CLAVE.bat`.

El panel, catálogo de tablas y SQL Studio consultarán el backend conectado a PostgreSQL 19. Si la API no está conectada, el Studio debe mostrar el estado de conexión en lugar de presentar datos de demostración como si fueran datos reales.

## 5. Prueba integral de creación de proyectos

Ejecuta `PRUEBA_ENGINE.bat`. La prueba crea un proyecto temporal, una base PostgreSQL separada, una tabla, realiza INSERT y SELECT y elimina solo ese proyecto temporal al terminar.

Si la prueba falla, no repitas la operación muchas veces. Ejecuta `VER_LOGS.bat` y revisa `%LOCALAPPDATA%\DragonBase\dragonbase-api-error.log`.

## 6. Detener y respaldar

- `PARAR_DRAGONBASE.bat` detiene solo la API de DragonBase; no detiene PostgreSQL ni elimina datos.
- `RESPALDAR_DRAGONBASE.bat` crea un volcado SQL del clúster y solicita la contraseña de `postgres` de forma interactiva.
- Guarda una copia adicional del respaldo en otro disco o ubicación segura.

## Límites conocidos de esta integración

- Requiere PostgreSQL 19 y Python 3.15 x64 instalados previamente; el instalador compilado no incorpora esos dos runtimes.
- Webhooks dispone de worker persistente y reintentos. Scheduler programa eventos por intervalo y los entrega mediante Webhooks; no es un cron general. Push requiere proveedor externo y Hosting no forma parte de la versión local para Windows.
- Realtime tiene un primer transporte PostgreSQL NOTIFY/WebSocket; su autorización granular necesita endurecimiento adicional antes de exponerlo a Internet.
- No es una versión de producción ni debe exponerse públicamente. Primero valida el flujo local y revisa `docs/ESTADO_FUNCIONES.md`.

## 7. Activar informes protegidos (0.9.3)

Esta función requiere la migración 004, una clave maestra local y un servidor SMTP configurado. No actives la emisión segura hasta completar los tres elementos.

1. Ejecuta `CONFIGURAR_INFORMES_SEGUROS.bat` una sola vez. El script conserva las credenciales existentes y agrega `DRAGONBASE_REPORT_MASTER_KEY` si todavía no existe.
2. Abre `%LOCALAPPDATA%\DragonBase\.env` en un editor local y completa `DRAGONBASE_SMTP_HOST`, `DRAGONBASE_SMTP_PORT`, `DRAGONBASE_SMTP_USER`, `DRAGONBASE_SMTP_PASSWORD`, `DRAGONBASE_SMTP_FROM` y `DRAGONBASE_SMTP_SSL`. No pegues estos secretos en el chat ni en GitHub.
3. Configura `DRAGONBASE_PUBLIC_URL` con una dirección accesible por el destinatario. `http://127.0.0.1:8765` solo funciona en la misma PC; para una empresa o servidor usa una URL HTTPS/DNS accesible.
4. Ejecuta una sola vez, en SQL Shell conectado a `dragonbase_control` como `postgres`:

```text
\c dragonbase_control postgres
\i 'C:/RUTA/DragonBase/database/migrations/004_secure_report_vault.sql'
```

5. Reinicia `INICIAR_DRAGONBASE.bat`.

El propietario recibe un OTP de seis dígitos (10 minutos, máximo cinco intentos). Tras verificarlo, recibe la contraseña AES-256 del PDF; el destinatario recibe un código de descarga independiente, de un solo uso, válido por 24 o 48 horas. El PDF solo muestra el ID del informe y la marca de agua; nunca imprime la contraseña. Los dos correos deben ser diferentes.

**Límite importante:** el vencimiento afecta al código de descarga, no a la contraseña de una copia PDF ya descargada. Para revocar una copia ya entregada se necesita un visor web controlado sin descarga; incluso eso no impide capturas de pantalla. La verificación por correo demuestra control del buzón, no titularidad legal de la empresa.

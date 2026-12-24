# Validación local DragonBase · Windows / PostgreSQL 19

## Prerrequisitos de esta integración

- Windows x64.
- PostgreSQL 19 x64 instalado como servicio `postgresql-x64-19` y escuchando en `127.0.0.1:5432`.
- SQL Shell (psql) y pgAdmin 4 incluidos con PostgreSQL.
- Python 3.15 x64 disponible con `py -3.15` (el iniciador usa el Python Install Manager).
- Internet en el primer inicio para descargar las dependencias Python.

## Adaptar la base de control existente

No ejecutes `database/control_schema.sql` sobre una base ya creada, salvo que sea una instalación completamente nueva. En la instalación existente del equipo, conserva `dragonbase_control` y sus cinco tablas.

En SQL Shell conectado como `postgres`:

```text
\c dragonbase_control postgres
\i 'C:/RUTA/DragonBase/database/migrations/001_native_control_plane.sql'
\i 'C:/RUTA/DragonBase/database/migrations/003_project_cleanup.sql'
\c postgres postgres
\i 'C:/RUTA/DragonBase/database/002_prepare_provisioner.sql'
\password dragonbase_provisioner
```

Sustituye `C:/RUTA/DragonBase` por la ruta real donde extraigas el proyecto. La contraseña se establece de forma interactiva; no la pegues en archivos ni mensajes.

## Configurar DragonBase

1. Ejecuta `CONFIGURAR_DRAGONBASE.bat`.
2. Introduce la contraseña de `dragonbase_app` que ya configuraste.
3. Introduce la contraseña nueva de `dragonbase_provisioner`.
4. El configurador valida ambos logins con `psql`, confirma PostgreSQL 19 y guarda secretos en `%LOCALAPPDATA%\DragonBase\.env` con ACL local.
5. No subas ese `.env` a GitHub.

## Iniciar y probar

1. Instala Python 3.15 x64 y valida `py -3.15 --version`.
2. Ejecuta `INICIAR_DRAGONBASE.bat`. En el primer inicio se crea `%LOCALAPPDATA%\DragonBase\.venv` y se instalan dependencias.
3. El API verifica PostgreSQL 19, tablas del control plane y permisos de provisioner.
4. Abre `http://127.0.0.1:8765`, pulsa Conectar y pega la llave mostrada por `VER_CLAVE.bat`.
5. Crea un proyecto. DragonBase crea una base separada y tablas de demostración.
6. Ejecuta `PRUEBA_ENGINE.bat`: crea un proyecto temporal, tabla, INSERT y SELECT, y elimina únicamente ese proyecto temporal al terminar.

## Suite de aceptación ampliada

Ejecuta `PRUEBA_PLATAFORMA.bat`. El script importa las variables desde `%LOCALAPPDATA%\DragonBase\.env`, prepara las dependencias de desarrollo y ejecuta pruebas unitarias y la prueba integral `tests/test_api_integration.py` sobre PostgreSQL 19 real. Incluye Auth/refresh, API Keys, RLS, Storage privado, Document DB, tickets Realtime, migraciones y bloqueo de SQL peligroso. El proyecto de integración es temporal y se elimina al finalizar. El informe se guarda en `%LOCALAPPDATA%\DragonBase\reports`. No publica secretos ni modifica el proyecto DragonBase Prueba.

## Archivos y diagnóstico

- Configuración local: `%LOCALAPPDATA%\DragonBase\.env`
- Logs: `%LOCALAPPDATA%\DragonBase\dragonbase-api.log` y `dragonbase-api-error.log`
- Storage: `%LOCALAPPDATA%\DragonBase\storage`
- Backups: `%LOCALAPPDATA%\DragonBase\backups`
- `VER_LOGS.bat`: muestra logs locales.
- `RESPALDAR_DRAGONBASE.bat`: pide la contraseña de `postgres` y ejecuta `pg_dumpall`.
- `PARAR_DRAGONBASE.bat`: detiene DragonBase API; no detiene PostgreSQL ni elimina datos.

## Qué todavía no se ha validado en este entorno de construcción

La integración real contra la instalación PostgreSQL 19 del usuario debe probarse en Windows. El contenedor de trabajo no comparte ese servidor ni sus contraseñas. GitHub Actions ejecutará una instancia PostgreSQL 19 efímera para repetir las pruebas de API y generar el launcher Windows.

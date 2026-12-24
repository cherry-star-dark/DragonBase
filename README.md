# DragonBase Studio · PostgreSQL 19 Native · Studio 0.10.0

DragonBase es una plataforma local de administración de datos para Windows PC. El runtime local utiliza **PostgreSQL 19 instalado como servicio nativo del equipo**; Studio conserva su interfaz oscura con acentos rojo cereza y el isotipo del dragón.

> Esta entrega es una integración de desarrollo para probar el motor en el equipo local. No debe considerarse una plataforma lista para producción ni un ejecutable independiente de todos los prerrequisitos.

## Qué incluye

- Studio web local en `http://127.0.0.1:8765`, servido por DragonBase API.
- Conexión a PostgreSQL 19 en `127.0.0.1:5432`.
- Plano de control `dragonbase_control`, esquema `control`.
- Roles separados `dragonbase_app` y `dragonbase_provisioner`.
- Creación de bases independientes por proyecto.
- Explorador de tablas, columnas y filas, CRUD básico y SQL Studio.
- Módulos iniciales de Auth, RLS, Storage, Document DB, Realtime, migraciones y auditoría, con los límites detallados en `docs/ESTADO_FUNCIONES.md`.
- SDK JavaScript, CLI, scripts de configuración, arranque, respaldo y prueba.
- Portal multiusuario `/platform`: cuentas de plataforma, organizaciones, membresías, invitaciones, MFA TOTP, recuperación de contraseña y administración de proyectos por organización.
- Autorización por membresía para rutas de proyecto, rate limiting persistente, Realtime tickets de un solo uso para administradores de proyecto y worker de webhooks firmado con reintentos.
- GitHub Actions: pruebas contra PostgreSQL 19 en un runner Windows y compilación exclusiva del instalador Windows.

## Prerrequisitos para el runtime local

1. Windows 10/11 x64.
2. PostgreSQL 19 x64 instalado y servicio `postgresql-x64-19`.
3. PostgreSQL escuchando en `127.0.0.1:5432`.
4. Python 3.15 x64 disponible mediante Python Install Manager (`py -3.15`). El iniciador usa ese runtime explícitamente para evitar alias rotos de WindowsApps.
5. Conexión a Internet en el primer inicio para instalar dependencias Python.

No se necesita Docker Desktop para iniciar DragonBase en Windows. GitHub Actions instala PostgreSQL 19 temporal en un runner Windows para ejecutar las pruebas de integración antes de compilar el instalador.

## Preparar la instalación PostgreSQL 19 existente

Ya tienes creadas `dragonbase_control`, el esquema `control`, las tablas base y el rol `dragonbase_app`. **No ejecutes `database/control_schema.sql`** sobre esa base existente: el script solo es para una instalación nueva.

Abre SQL Shell (psql) como `postgres` y ejecuta estas órdenes, reemplazando la ruta por la carpeta donde extraigas DragonBase:

```text
\c dragonbase_control postgres
\i 'C:/RUTA/DragonBase/database/migrations/001_native_control_plane.sql'
\i 'C:/RUTA/DragonBase/database/migrations/003_project_cleanup.sql'
\i 'C:/RUTA/DragonBase/database/migrations/004_secure_report_vault.sql'
\i 'C:/RUTA/DragonBase/database/migrations/005_multi_tenant_platform.sql'
\c postgres postgres
\i 'C:/RUTA/DragonBase/database/002_prepare_provisioner.sql'
\password dragonbase_provisioner
```

La migración 001 agrega las tablas/columnas faltantes de Auth, Storage, Realtime, claves y migraciones. La migración está diseñada para conservar las cinco tablas que ya creaste. La migración 001 endurece `dragonbase_app` como NOINHERIT/NOBYPASSRLS, conserva sus permisos explícitos y agrega las tablas de servicios. El script 002 crea el usuario separado `dragonbase_provisioner`; asígnale contraseña con `\password` en psql. No compartas esa contraseña. Si PostgreSQL y los proyectos ya están configurados, respalda primero y ejecuta `MIGRAR_DRAGONBASE_MULTIUSUARIO.bat` una sola vez; solicita la contraseña de `postgres` y aplica la migración aditiva 005 sin reasignar ni borrar proyectos.

## Configurar credenciales locales

1. Ejecuta `CONFIGURAR_DRAGONBASE.bat` desde la carpeta DragonBase.
2. Introduce la contraseña que ya asignaste a `dragonbase_app`.
3. Introduce la contraseña de `dragonbase_provisioner`.
4. El configurador valida ambas conexiones con `psql` y verifica los privilegios del provisioner.
5. Guarda secretos en `%LOCALAPPDATA%\DragonBase\.env` y restringe sus ACL. El archivo no está dentro del repositorio.

El configurador conserva los secretos locales existentes para no invalidar innecesariamente JWT, API Keys o credenciales runtime cuando vuelvas a ejecutarlo.

## Iniciar DragonBase

1. Ejecuta `INICIAR_DRAGONBASE.bat`.
2. En el primer inicio se crea `%LOCALAPPDATA%\DragonBase\.venv` e instala `requirements.txt` (requiere Internet una vez). El código de la aplicación puede instalarse bajo `Program Files`; el entorno escribible permanece en el perfil del usuario.
3. El script comprueba el servicio PostgreSQL 19, inicia FastAPI y revisa `/api/v1/health`.
4. Abre `http://127.0.0.1:8765`.
5. Para administración local, utiliza la llave que muestra `VER_CLAVE.bat`. Para acceso multiusuario, abre `http://127.0.0.1:8765/platform`, registra/verifica una cuenta, crea una organización e inicia sesión.
6. Crea un proyecto en la organización desde Platform; DragonBase crea una base PostgreSQL independiente. Usa **Abrir DragonBase Studio** para entrar al proyecto con tu sesión de organización.

## Prueba real del motor

Ejecuta `PRUEBA_ENGINE.bat`. La prueba crea un proyecto temporal, crea una tabla, ejecuta INSERT y SELECT contra PostgreSQL 19 y elimina exclusivamente ese proyecto temporal al terminar. Si falla la limpieza, el script lo advierte y muestra el nombre de la base para revisión.

## Validación funcional ampliada

Ejecuta `PRUEBA_PLATAFORMA.bat` para correr la suite de aceptación contra tu PostgreSQL 19 real. La prueba carga las credenciales desde `%LOCALAPPDATA%\DragonBase\.env` sin mostrarlas, crea un proyecto temporal y valida alta de usuario, JWT/refresh, RLS deny-by-default y propiedad, API keys, Storage privado, Document DB, tickets Realtime, bloqueo de SQL peligroso y migraciones. Al terminar elimina el proyecto temporal. El informe queda en `%LOCALAPPDATA%\DragonBase\reports`. Requiere conexión local a PostgreSQL y descarga de dependencias de prueba en la primera ejecución.

## Otros comandos

- `PARAR_DRAGONBASE.bat`: detiene únicamente DragonBase API. No detiene PostgreSQL ni elimina datos.
- `RESPALDAR_DRAGONBASE.bat`: solicita la contraseña del superusuario `postgres` y genera un `pg_dumpall` en `%LOCALAPPDATA%\DragonBase\backups`.
- `VER_LOGS.bat`: muestra logs estándar y de error.
- `VER_CLAVE.bat`: muestra la llave local; no la compartas.
- `ABRIR_API_DOCS.bat`: abre Swagger/OpenAPI en `/docs`.
- `MIGRAR_DRAGONBASE_MULTIUSUARIO.bat`: aplica la migración aditiva 005 a una base existente; requiere backup y credencial de `postgres`.

## Archivos locales

- Configuración y secretos: `%LOCALAPPDATA%\DragonBase\.env`
- Logs: `%LOCALAPPDATA%\DragonBase\dragonbase-api.log` y `dragonbase-api-error.log`
- Storage: `%LOCALAPPDATA%\DragonBase\storage`
- Respaldos: `%LOCALAPPDATA%\DragonBase\backups`

Nunca subas `.env`, volcados SQL o contraseñas a GitHub. El instalador no elimina esas carpetas ni los datos de PostgreSQL al desinstalar.

## GitHub

Sube el contenido de este proyecto al repositorio `DragonBase`. El workflow `.github/workflows/build dragonbase.yml` ejecuta las pruebas con PostgreSQL 19 temporal en un runner Windows, crea los roles y tablas de control y, si todas las pruebas pasan, compila el instalador de Windows.

La compilación genera el launcher gráfico y el instalador Windows Installer `.msi` mediante WiX 7. El paquete no incluye PostgreSQL ni Python: ambos deben estar instalados localmente. La compilación real debe verificarse ejecutando GitHub Actions en el repositorio; el código local no demuestra por sí solo que el MSI haya sido generado con éxito.

Antes de activar este flujo, retira de `.github/workflows` el workflow anterior `ci-windows.yml` para evitar que GitHub ejecute un pipeline viejo en paralelo. Las instrucciones para respaldar y mover los archivos anteriores están en `LIMPIEZA_PLATAFORMAS_ANTERIORES.txt`. Conserva como único workflow de publicación `build dragonbase.yml`.

## Seguridad / estado

- `dragonbase_app`: operaciones normales, sin SUPERUSER, CREATEDB ni CREATEROLE.
- `dragonbase_provisioner`: solo aprovisionamiento, CREATEDB/CREATEROLE pero sin SUPERUSER; su secreto queda local.
- `postgres`: administración manual, no se utiliza en las conexiones normales de la API.
- PostgreSQL local y FastAPI escuchan en loopback por defecto. El flujo de entrega genera únicamente el instalador de escritorio para Windows.
- Las Service API Keys son solo para servidores confiables. Los clientes de organización se autentican con JWT de plataforma y membresía; no reciben `DRAGONBASE_ADMIN_KEY`.
- RLS se activa y fuerza en tablas de proyecto; las políticas públicas deben configurarse explícitamente. Proyectos heredados sin `organization_id` permanecen accesibles solo por la llave local hasta su asignación expresa.
- En producción configura `DRAGONBASE_ENV=production`, URL HTTPS, `DRAGONBASE_CORS_ORIGINS` y `DRAGONBASE_ALLOWED_HOSTS` explícitos.

Guía paso a paso: `docs/PRIMERA_CONEXION_PG19.md`. Consulta también `docs/ARQUITECTURA.md`, `docs/ESTADO_FUNCIONES.md`, `docs/VALIDACION_LOCAL.md` y `docs/OBJETIVO_70.md` para los límites y criterios de aceptación.

## Empaquetado Windows PC

DragonBase genera una entrega de escritorio para Windows PC mediante un instalador Windows Installer `.msi` de WiX 7. El launcher gráfico se incluye dentro del MSI. Requiere PostgreSQL 19 x64 y Python 3.15 x64 instalados previamente. Guía: `docs/INSTALACION_WINDOWS_PC.md`.

El workflow `.github/workflows/build dragonbase.yml` ejecuta la integración con PostgreSQL 19 en un runner Windows y después compila el instalador de Windows. No genera paquetes de escritorio para otros sistemas operativos.

## Informes y documentos

DragonBase incluye un módulo de informes PDF por proyecto. Consulta `docs/INFORMES_Y_DOCUMENTOS.md` para generar documentos de empresa/ejercicio con el nuevo emblema DragonBase, periodo, resumen, tabla de datos, indicadores numéricos, marca de agua individualizada, restricciones PDF y registro de exportación en auditoría.


## Informes protegidos

Antes de emitir informes seguros, ejecuta `CONFIGURAR_INFORMES_SEGUROS.bat` en Windows para generar la clave maestra si falta, configura SMTP y una `DRAGONBASE_PUBLIC_URL` accesible por el destinatario, y aplica una sola vez `database/migrations/004_secure_report_vault.sql` en `dragonbase_control` como `postgres`. El flujo envía un OTP de propietario (10 minutos, cinco intentos), la contraseña AES-256 del PDF al propietario y un código independiente de descarga al destinatario (24 horas por defecto o 48 horas máximo, un solo uso). Los correos del propietario y destinatario deben ser distintos. El PDF contiene marca de agua e ID de informe, nunca la contraseña. Consulta `docs/SEGURIDAD_REPORTES_ENCRIPTADOS.md` y `docs/PRIMERA_CONEXION_PG19.md`.

## Portal multiusuario y organizaciones

El portal de cuentas está en `/platform`. La guía de endpoints, roles, MFA, invitaciones, recuperación, aislamiento, Realtime y webhooks está en `docs/MULTIUSUARIO_ORGANIZACIONES.md`. La suite automatizada incluye pruebas PostgreSQL de aislamiento entre organizaciones, roles, revocación de sesiones, MFA y secretos de webhooks.

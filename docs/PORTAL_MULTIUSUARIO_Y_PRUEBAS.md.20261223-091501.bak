# DragonBase — Portal multiusuario y registro de pruebas

## Qué se incorporó

- Se agregó al menú lateral de DragonBase Studio el acceso **Portal multiusuario**, que abre la ruta existente `/platform`.
- Se conserva la página `frontend/platform.html` que ya incluye registro, inicio de sesión, verificación de correo, recuperación de contraseña, MFA, organizaciones, miembros, invitaciones y proyectos por organización.
- Se conserva la actualización correctiva anterior: protección ante renderizados tardíos, verificación de nodos del render principal, pantalla de tareas programadas y textos aclaratorios de Webhooks y Realtime.
- Se añadió una prueba de contrato para verificar que el menú enlace al portal, que la página contenga los controles principales y que el servidor declare la ruta `/platform`.
- Se añadió un ejecutor para correr la suite completa de pruebas y guardar un registro local.

## Capacidades que el código ya contiene

La página `/platform` ofrece los formularios de registro e inicio de sesión de la plataforma. El backend declara rutas para verificación por correo, renovación de sesión, recuperación de contraseña, MFA, organizaciones, membresías, invitaciones y proyectos asociados a una organización. La prueba de integración `test_platform_multi_tenant_accounts_mfa_invites_and_project_isolation` está en `tests/test_api_integration.py` y prueba flujos de dos cuentas, invitación, permisos, cuenta externa, Realtime de un solo uso, webhooks, scheduler y MFA.

Que existan estas rutas y pruebas no sustituye una ejecución contra la instalación real del usuario. La prueba de integración requiere una base PostgreSQL de prueba, variables de entorno y servicios configurados.

## Cómo ejecutar las pruebas en Windows

1. Extrae el ZIP.
2. Ejecuta `APLICAR_ACTUALIZACION_PORTAL_MULTIUSUARIO.bat` para integrar los archivos a tu carpeta DragonBase.
3. Después de haber configurado DragonBase y preparado su entorno Python, ejecuta `PROBAR_PORTAL_MULTIUSUARIO.bat`.
4. Revisa el archivo de resultados que se crea en `reportes_pruebas` dentro del proyecto.

El ejecutor carga las variables del archivo protegido `%LOCALAPPDATA%\DragonBase\.env` cuando existe. No muestra sus valores. Si la instalación de prueba no tiene las variables requeridas, pytest marcará como omitidas las pruebas de integración que dependan de ellas; eso no se debe interpretar como una prueba aprobada.

## Pruebas incluidas en la suite

La suite ejecuta todos los archivos `tests/test_*.py`, incluidos:

- `tests/test_api_integration.py`, con la prueba específica de cuentas multiusuario, invitaciones y aislamiento de proyectos.
- `tests/test_openapi_contracts.py`, para rutas y contratos de API.
- `tests/test_tenancy_security.py`, para MFA, cifrado de secretos y controles estructurales multi-tenant.
- `tests/test_project_config.py`, `tests/test_security.py` y `tests/test_reporting.py`.
- `tests/test_platform_portal_contract.py`, añadido en esta actualización para comprobar el enlace del menú y la estructura del portal.

El mismo ejecutor valida el proyecto con `scripts/validate_project.py` y, cuando Node.js está instalado, comprueba la sintaxis de los dos archivos JavaScript del frontend.

## Pruebas manuales para el usuario

Estas comprobaciones quedan pendientes hasta ejecutarlas en la instalación real:

1. Abrir DragonBase Studio y entrar por **Plataforma → Portal multiusuario**.
2. Registrar una cuenta con un correo al que se tenga acceso y completar la verificación recibida.
3. Iniciar sesión y crear una organización.
4. Crear un proyecto dentro de esa organización y comprobar que aparece en el portal.
5. Invitar una segunda cuenta con rol de solo lectura y aceptar la invitación desde esa cuenta.
6. Confirmar que la cuenta invitada puede ver la organización, pero que el rol de solo lectura no permite administrar el proyecto en Studio.
7. Cambiar el rol a desarrollador y comprobar el acceso autorizado.
8. Crear una tercera cuenta sin invitación y comprobar que no puede enumerar ni abrir el proyecto ajeno.
9. Activar MFA, probar el inicio de sesión con MFA y comprobar que un código de recuperación no se pueda reutilizar.
10. Comprobar el acceso a Realtime con un ticket de un solo uso y crear, consultar y eliminar una tarea programada.

Para la prueba de acceso desde internet también se necesita un servidor publicado, dominio, HTTPS y la configuración de correo correspondiente. La navegación local a `/platform` no demuestra por sí sola que el servidor ya esté publicado en internet.

## Registro de ejecución de validación de esta actualización

Se ejecutó la validación sobre una copia de trabajo del proyecto, no sobre la instalación PostgreSQL del equipo del usuario. Resultados observados:

- `python -m pytest -q tests --tb=short`: **32 PASSED, 3 SKIPPED**.
- Las 3 omitidas fueron: el contrato OpenAPI por no estar disponible el driver `psycopg`, y dos pruebas de integración por faltar variables de entorno de PostgreSQL/provisionador/secretos. No se cuentan como aprobadas.
- `python scripts/validate_project.py`: **PASS**.
- `python -m compileall -q app`: **PASS**.
- `node --check frontend/dragonbase-bridge.js`: **PASS**.
- `node --check frontend/dragonbase-modules.js`: **PASS**.
- `python scripts/frontend_mock_test.py`: **FAILED**, en la aserción de la línea 78, que esperaba encontrar `PostgreSQL` en el texto de `.topstatus`. La causa no quedó determinada y el fallo no se declara corregido.
- No se probó una conexión a la base PostgreSQL del usuario ni una publicación real en internet.

El archivo `PROBAR_PORTAL_MULTIUSUARIO.bat` genera un registro nuevo en `reportes_pruebas`. Ahora también intenta ejecutar la prueba de navegador cuando Playwright está instalado; si falla, registra `FAILED` sin ocultar los resultados anteriores. Los resultados de tu equipo deben añadirse al registro y prevalecen sobre esta validación de copia de trabajo.

## Actividades todavía pendientes (no se presentan como implementadas)

Estas funciones se omitieron de esta actualización porque el código disponible no demuestra que estén terminadas. Se registran aquí para que puedan desarrollarse y probarse en una entrega posterior, sin inventar resultados:

- **Edge Functions:** falta un runtime aislado y seguro para ejecutar código de usuarios.
- **Realtime con RLS por fila:** actualmente transmite metadatos de cambios; no se ha demostrado autorización individual de cada fila en ese canal.
- **Hosting integrado:** no se incorporó un servicio completo para publicar las aplicaciones de los usuarios.
- **Notificaciones Push:** no se incorporó un servicio de notificaciones push.
- **Programación avanzada tipo cron:** el scheduler existente trabaja por intervalos y emite eventos a la cola de webhooks; no equivale a un cron completo ni ejecuta código arbitrario.
- **Publicación multiusuario en internet:** requiere servidor, dominio, HTTPS, correo transaccional y pruebas externas; la ruta local `/platform` no demuestra que esté publicado.

Esta actualización no vuelve a ejecutar ni modifica la migración `005_multi_tenant_platform.sql`; tampoco modifica `.env`, contraseñas, llaves, datos ni proyectos existentes.

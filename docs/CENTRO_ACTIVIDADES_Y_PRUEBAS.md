# Centro de actividades y pruebas

## Qué añade esta actualización

Agrega a DragonBase Studio el menú **Operación → Actividades y pruebas**. La pantalla ejecuta comprobaciones GET de solo lectura y muestra los resultados reales que devuelve la instalación abierta en el navegador.

Comprobaciones incluidas:

1. `GET /api/v1/health`: comprueba que la API responda y reporte su conexión PostgreSQL.
2. `GET /api/v1/ready`: comprueba que el backend reporte `ready`, PostgreSQL 19 y `multi_tenant=true`.
3. `GET /platform`: comprueba que el servidor entregue el portal multiusuario y que aparezcan los formularios de acceso y registro.
4. `GET /api/v1/projects/{id}/tables`: cuando hay sesión autenticada y proyecto seleccionado, comprueba el acceso al catálogo del proyecto.
5. `GET /api/v1/projects/{id}/schedules`: cuando hay sesión autenticada y proyecto seleccionado, comprueba la consulta del scheduler.

Las pruebas no crean usuarios, no crean proyectos, no cambian datos, no ejecutan SQL y no vuelven a aplicar migraciones.

## Registro

El historial de ejecuciones se guarda en `localStorage` del navegador actual, limitado a las últimas 20 ejecuciones. No se presenta como un registro central ni como información persistida en PostgreSQL. Borrar los datos del navegador o cambiar de perfil puede eliminarlo.

## Estados

- **APROBADA**: el endpoint respondió y cumplió la condición comprobada.
- **FALLIDA**: el endpoint respondió con error o no cumplió la condición. El detalle visible muestra el error recibido.
- **OMITIDA**: requiere una sesión autenticada y un proyecto seleccionado, y esos requisitos no estaban disponibles al ejecutar. No cuenta como aprobada.

## Pruebas manuales que quedan por realizar

Estas pruebas requieren cuentas y acciones reales. La pantalla las enumera para guiar la revisión, pero no las marca automáticamente:

1. Registrar una cuenta y completar la verificación del correo.
2. Crear una organización y un proyecto.
3. Invitar una segunda cuenta con rol de solo lectura.
4. Verificar que la segunda cuenta no pueda administrar el proyecto.
5. Probar una tercera cuenta sin invitación y verificar que no tenga acceso al proyecto ajeno.

## Instalación

1. Extrae el ZIP.
2. Ejecuta `APLICAR_CENTRO_PRUEBAS.bat`.
3. Presiona Enter para usar la carpeta DragonBase predeterminada o pega la ruta correcta.
4. Abre/reinicia DragonBase Studio.
5. En el menú lateral entra a **Operación → Actividades y pruebas** y pulsa **Ejecutar comprobaciones**.
6. Revisa el resultado de cada endpoint y el historial.

La instalación crea copias `.bak` de todos los archivos reemplazados. No modifica la base de datos, el archivo `.env`, contraseñas, llaves, proyectos ni las migraciones.

## Validación del código de esta actualización

La actualización fue integrada en una copia de trabajo del paquete DragonBase Native PG19 y se ejecutaron estas comprobaciones:

- Suite actual (fuente 0.10.0): **44 aprobadas, 3 omitidas**; el test Playwright simulado también cubre Storage, Métricas, Secretos, Funciones SQL y Extensiones.
- `scripts/validate_project.py`: **PASS**.
- `python -m compileall -q app tests`: **PASS**.
- `node --check` para `dragonbase-bridge.js` y `dragonbase-modules.js`: **PASS**.
- Sintaxis de los tres bloques JavaScript inline de `DragonBase.html`: **PASS**.
- `scripts/frontend_mock_test.py`: **FAILED** en la aserción de la línea 78, que esperaba que `.topstatus` contuviera `PostgreSQL`. La causa no se ha determinado ni se declara corregida.

Las tres pruebas omitidas fueron: importación del contrato OpenAPI por falta del driver `psycopg` y dos pruebas de integración que requieren `DATABASE_URL`, `DRAGONBASE_PROVISIONER_URL`, `DRAGONBASE_ADMIN_KEY`, `DRAGONBASE_ROLE_SECRET`, `DRAGONBASE_JWT_SECRET` y `DRAGONBASE_API_KEY_PEPPER`. Esta validación se hizo en una copia de trabajo, no en la base de datos de tu computadora ni contra cuentas multiusuario reales.

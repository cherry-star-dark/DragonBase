# Corrección de informes seguros y validación local

## Cambios

- Se mantiene el endpoint Studio `POST /api/v1/projects/{project_id}/reports/secure/request` con su contrato HTTP original.
- Se extrae la lógica compartida a `_request_secure_project_report`, con `runtime_context` como argumento interno keyword-only. No se convierte en un campo controlable por el cliente ni en un parámetro del esquema FastAPI.
- El endpoint público de informes seguros pasa a llamar al manejador interno después de validar API key, scope y sesión.
- El contexto autenticado se reenvía a `_generate_project_report`, que aplica la identidad PostgreSQL para las políticas RLS al seleccionar las filas.
- La creación y solicitud del informe registra como actor al usuario o API key cuando existe contexto; Studio conserva el actor de administración.
- La validación permite que la instalación local conserve un `.env.txt` ignorado, pero comprueba que el instalador Windows no lo empaquete. No se lee, copia, imprime ni modifica `.env.txt`.

## Archivos que actualiza el instalador

- `app/main.py`
- `app/extended.py`
- `scripts/validate_project.py`
- `tests/test_project_config.py`
- `tests/test_secure_report_context_contract.py`
- `scripts/run-secure-reports-fix-validation.ps1`
- `PROBAR_CORRECCION_REPORTES.bat`
- documentación de esta corrección

## Sin cambios

No se modifica PostgreSQL, ninguna migración, `.env.txt`, credenciales, secretos, datos de usuario ni archivos de almacenamiento. No se ejecuta ninguna migración.

## Pruebas realizadas en la copia de validación

- `python -m compileall -q app scripts tests`: correcto.
- `python -m pytest -q tests --tb=short`: 37 aprobadas, 3 omitidas.
- `python scripts/validate_project.py`: correcto.
- `node --check frontend/dragonbase-bridge.js`: correcto.
- `node --check frontend/dragonbase-modules.js`: correcto.

Las tres pruebas omitidas dependen de servicios/variables de integración no disponibles en este entorno. La prueba PostgreSQL real debe repetirse en la computadora del usuario, donde están configurados esos servicios.

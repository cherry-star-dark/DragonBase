# Informe de verificaciones del paquete DragonBase

Fecha de preparación: 18 de diciembre de 2026.

## Comprobaciones ejecutadas en el entorno de construcción

- `python -m pytest -q`: **13 passed, 1 skipped**.
  - El test omitido es la integración con PostgreSQL, porque este entorno de construcción no tiene acceso al servidor PostgreSQL 19 instalado en el PC de Leonardo.
- `python scripts/validate_project.py`: **PASS**.
- `python -m compileall -q app tests scripts packaging/windows`: **PASS**.
- `node --check` para bridge, módulos del Studio, SDK y CLI: **PASS**.
- `python scripts/frontend_mock_test.py`: **PASS** (navegación, catálogo, inspección, inserción/edición simuladas, SQL Studio y cambio de proyecto; sin errores JavaScript de página).
- `tests/test_api_integration.py` incluye una prueba integral real para ejecutar en el PostgreSQL 19 local: proyecto temporal, API Keys, Auth/JWT/refresh, RLS, aislamiento entre usuarios, Storage privado, Document DB, ticket Realtime, bloqueo SQL, migraciones y limpieza del proyecto temporal.

## Ejecución en el Windows del usuario

1. Inicia DragonBase al menos una vez y confirma que `%LOCALAPPDATA%\DragonBase\.venv` existe.
2. Ejecuta `PRUEBA_PLATAFORMA.bat`.
3. El script carga variables desde `%LOCALAPPDATA%\DragonBase\.env` sin mostrarlas.
4. Instala las dependencias de prueba si faltan y ejecuta pruebas unitarias + integración contra PostgreSQL 19 local.
5. Revisa el informe generado en `%LOCALAPPDATA%\DragonBase\reports`.

## Interpretación

Este informe valida código y la maqueta del Studio en el entorno de construcción. No certifica por sí mismo la instalación Windows, autenticación multiusuario, servicios extendidos ni pruebas de integración en el equipo del usuario. La suite local debe terminar sin errores y sin saltar `test_api_integration` antes de declarar ese bloque funcional.

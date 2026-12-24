# Resultados y límites conocidos — DragonBase 0.10.0

## Validación de esta copia de trabajo

Validación ejecutada el 23 de diciembre de 2026 sobre la copia de código extraída del ZIP del proyecto; no se conectó al PostgreSQL local del usuario.

- `python -m pytest -q tests`: **44 aprobadas, 3 omitidas**. Las omitidas requieren variables y un servicio PostgreSQL de integración.
- `python scripts/validate_project.py`: aprobado.
- `python -m compileall -q app tests scripts packaging/windows`: aprobado.
- `node --check frontend/dragonbase-bridge.js`: aprobado.
- `node --check frontend/dragonbase-modules.js`: aprobado.
- Sintaxis del JavaScript inline de `frontend/platform.html`: aprobada con Node.js.
- `scripts/frontend_mock_test.py`: aprobado con API simulada; comprueba dashboard, tablas, inserción/edición, SQL Studio, cambio de proyecto, Storage vacío, métricas, Secretos, Funciones SQL y Extensiones.
- XML de `packaging/windows/DragonBase.wxs`: bien formado.

## Lo que estos resultados no prueban

- No se ejecutó el MSI en Windows ni se produjo el instalador en este contenedor Linux. La compilación real debe realizarse en Windows local o en GitHub Actions.
- Las tres pruebas omitidas no certifican el PostgreSQL 19 del usuario ni el aislamiento de dos organizaciones en el equipo destino.
- El test del frontend utiliza una API simulada, no demuestra el funcionamiento de una base local real.
- No se ha realizado auditoría de seguridad, prueba de carga, prueba de recuperación de backups ni firma Authenticode del MSI.

## Límites funcionales explícitos

- Realtime entrega metadatos con los límites documentados; no es un feed público completo por usuario.
- Funciones SQL y Extensiones son catálogos de solo lectura.
- Scheduler trabaja por intervalos y encola eventos para Webhooks; no es cron general ni ejecuta código arbitrario.
- Edge Functions no dispone de runtime aislado para ejecutar código de usuario.
- Hosting requiere infraestructura externa y no forma parte del paquete PC.
- Push requiere elegir e integrar un proveedor.
- La pantalla Secretos informa si las variables están configuradas; nunca expone sus valores.

Antes de distribuir, ejecutar el workflow de PostgreSQL 19, descargar el MSI, instalarlo en Windows limpio y completar el checklist de `docs/INSTALACION_WINDOWS_PC.md`.

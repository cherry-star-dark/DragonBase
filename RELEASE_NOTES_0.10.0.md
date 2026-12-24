# DragonBase 0.10.0 — Studio funcional y empaquetado MSI

## Cambios

- Endpoints de estado de configuración: devuelve disponibilidad de componentes sin revelar valores secretos.
- Catálogo de funciones y procedimientos SQL del proyecto (solo lectura).
- Catálogo de extensiones PostgreSQL ya instaladas (solo lectura).
- Métricas por tabla con tamaño, filas estimadas, inserciones, actualizaciones y eliminaciones.
- Studio: pantallas reales para Secretos/Configuración, Funciones SQL, Extensiones y Referencia OpenAPI.
- Storage: estados vacíos, errores recuperables y protección contra escrituras sobre nodos DOM que ya fueron desmontados.
- Realtime: cierre al salir de la pantalla y protección de callbacks asíncronos obsoletos.
- Puente API: timeout controlado de solicitudes y mensajes de error legibles.
- Lanzador Windows con panel local, navegación y estado del motor.
- Pipeline Windows: empaquetado MSI mediante WiX 7; deja de publicar un setup Inno Setup `.exe`.
- Se excluyen secretos locales y residuos de compilación de la distribución.

## Límites explícitos

- Edge Functions no ejecuta código arbitrario de usuario.
- Hosting no está incluido en la aplicación local de escritorio.
- Push requiere configurar un proveedor externo.
- Realtime del SDK público mantiene limitaciones de autenticación/lectura indicadas en la documentación.
- Funciones y extensiones se inspeccionan; no se crean ni instalan desde el Studio en esta versión.
- El MSI instala la aplicación, no PostgreSQL 19 ni Python 3.15.

## Validación

La validación del código fuente se ejecuta con `python -m pytest -q tests`, `python scripts/validate_project.py`, `python -m compileall -q app tests` y `node --check` para los módulos JavaScript. Las pruebas que requieren PostgreSQL 19 se omiten cuando no hay servicio de integración. El MSI real se genera en Windows/GitHub Actions y necesita prueba de instalación limpia en Windows.

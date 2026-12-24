# Actualización integrada: Portal multiusuario y Centro de actividades y pruebas

Esta entrega combina el paquete del Portal multiusuario y el paquete del Centro de actividades y pruebas. La interfaz incluida es la versión más reciente de esos dos cambios: conserva la entrada al Portal y añade la pantalla de diagnóstico.

## Archivos de interfaz reemplazados

- `frontend/DragonBase.html`: conserva la entrada al Portal multiusuario y agrega la navegación a Actividades y pruebas.
- `frontend/dragonbase-bridge.js`: se conserva la corrección de acceso seguro a nodos de interfaz que pueden no estar presentes.
- `frontend/dragonbase-modules.js`: conserva los módulos del portal ya integrados en el Studio, el scheduler/webhooks/realtime corregidos anteriormente y agrega la pantalla de pruebas.

## Portal multiusuario

El paquete conserva el enlace a `/platform` y añade la prueba de contrato que comprueba los controles de acceso, registro, proyecto, invitaciones y MFA. El archivo `frontend/platform.html` y las rutas de backend deben permanecer en la instalación original; no se sustituyen con esta actualización.

## Centro de actividades y pruebas

La pantalla de Studio realiza las siguientes solicitudes de solo lectura:

1. `GET /api/v1/health` — disponibilidad de la API y datos PostgreSQL.
2. `GET /api/v1/ready` — estado listo, PostgreSQL 19 y `multi_tenant=true`.
3. `GET /platform` — disponibilidad del portal y presencia de los formularios de inicio de sesión y registro.
4. `GET /api/v1/projects/{id}/tables` — cuando hay sesión y proyecto activo.
5. `GET /api/v1/projects/{id}/schedules` — cuando hay sesión y proyecto activo.

No crea usuarios ni proyectos, no ejecuta SQL y no modifica información. Los resultados se guardan en el `localStorage` del navegador actual, limitados a las últimas 20 ejecuciones; no se presentan como auditoría central.

## Estados

- `APROBADA`: la respuesta cumplió la condición que comprueba la pantalla.
- `FALLIDA`: el endpoint falló o la respuesta no cumplió la condición.
- `OMITIDA`: no había sesión/proyecto activo o faltaba una condición necesaria. No significa aprobada.

## Pruebas manuales pendientes

Deben ejecutarse con cuentas reales: registrar y verificar correo, crear organización y proyecto, invitar otra cuenta con rol de solo lectura y confirmar que ni esa cuenta ni una cuenta externa no invitada puedan acceder indebidamente. La interfaz lista estas tareas; no simula que ya pasaron.

## Alcance de la instalación

Se reemplazan únicamente los tres archivos de interfaz indicados arriba. Se agregan dos pruebas, documentación y un ejecutor. No se toca la base de datos, las migraciones, el backend ni las credenciales.

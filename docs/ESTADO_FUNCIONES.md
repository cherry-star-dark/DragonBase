# Estado funcional de DragonBase 0.10.0

Esta matriz separa las funciones conectadas al backend de las capacidades que siguen limitadas o requieren infraestructura adicional. El aspecto visual no se considera evidencia de que una función esté implementada: cada módulo marcado como operativo consulta o modifica datos reales mediante API.

| Módulo | Estado | Alcance y límites |
|---|---|---|
| PostgreSQL 19 | Implementado | Integración nativa local; el servicio y datos permanecen en Windows. |
| Proyectos | Implementado | Bases independientes por proyecto con cuenta provisioner separada. |
| Explorador de tablas | Implementado | Catálogo, columnas, filas paginadas, claves, índices y CRUD visual. |
| SQL Studio | Implementado con límites | Una sentencia por petición, límites, timeout y bloqueo de administración del clúster. |
| API REST / OpenAPI | Implementado | Rutas reales expuestas por FastAPI; la referencia visual consume `/openapi.json`. No es una réplica completa de PostgREST. |
| API Keys | Implementado básico | Hash con pepper, scopes y revocación. Service keys solo en servidor confiable. |
| Auth de proyecto | Implementado básico | Contraseñas PBKDF2, JWT, refresh y revocación. |
| Plataforma multiusuario | Implementado | Organizaciones, membresías, invitaciones, sesiones, verificación de correo y MFA TOTP. Requiere migración 005. |
| RLS | Implementado con límites | Políticas PostgreSQL y aislamiento de organización; auditar las reglas antes de cargas críticas. |
| Storage | Implementado básico | Buckets/objetos locales y políticas de acceso; no CDN, antivirus ni replicación. |
| Document DB | Implementado básico | Documentos JSONB con propiedad y controles de usuario; no compatibilidad Firestore. |
| Realtime | Limitado | Tickets efímeros, autenticación y canal de metadatos; el SDK público aún necesita service key para esta función y no tiene feed individual completo. |
| Migraciones | Implementado básico | SQL transaccional y checksum; no rollback automático. |
| Auditoría | Implementado básico | Registra eventos instrumentados; no es un registro de cada consulta SQL. |
| Métricas | Implementado básico | Tamaño de base, conteos y estadísticas de tablas desde PostgreSQL. Las estadísticas de filas son estimadas por PostgreSQL. |
| Backups | Implementado por scripts | `pg_dumpall` local y listado de respaldos; exige prueba periódica de restauración. |
| Informes seguros | Implementado | PDF con cifrado AES-256, marca de agua, OTP al propietario, contraseña PDF separada y descarga de un solo uso. El flujo SMTP fue probado por el usuario. |
| Webhooks | Implementado | Cola persistente, worker, HTTPS, firma HMAC y reintentos. |
| Scheduler | Implementado por intervalo | Programa eventos por intervalo y los encola para el worker de webhooks; no es cron completo ni ejecuta código arbitrario. |
| Funciones SQL | Catálogo de solo lectura | Lista funciones/procedimientos PostgreSQL existentes; no crea ni ejecuta código desde Studio. |
| Extensiones | Catálogo de solo lectura | Lista extensiones instaladas. Instalación requiere administración explícita de PostgreSQL. |
| Secretos / Configuración | Diagnóstico operativo | Muestra si las variables necesarias están configuradas, nunca sus valores. Los secretos se editan en `%LOCALAPPDATA%\DragonBase\.env`. |
| Edge Functions | No implementado | No se ejecuta código arbitrario suministrado por usuarios. |
| Hosting | No incluido | La versión PC es local; requiere una infraestructura de publicación independiente. |
| Push | No implementado | Requiere seleccionar y configurar un proveedor externo. |
| SDK JavaScript | Básico | Operaciones Auth, datos, Storage, documentos y Realtime limitado. |
| CLI | Básico | Health, proyectos, tablas y SQL. |
| Instalador Windows | Fuente MSI preparada | WiX 7 genera un `.msi` en Windows/GitHub Actions. Requiere PostgreSQL 19 x64 y Python 3.15 x64 preinstalados. |

## Pantallas que deben reportar su estado real

- **Storage:** carga buckets reales y muestra un estado vacío o un error recuperable; no deja un spinner infinito.
- **Realtime:** detiene la conexión al salir de la pantalla y evita que callbacks antiguos modifiquen nodos DOM desmontados.
- **Secretos:** comprueba presencia de variables mediante el endpoint administrativo de estado; nunca entrega sus valores al navegador.
- **Métricas:** consulta agregados y estadísticas por tabla.
- **Funciones SQL y Extensiones:** consultan catálogos PostgreSQL en modo lectura.
- **Referencia API:** genera la lista desde OpenAPI de la instancia activa.
- **Scheduler:** administra trabajos por intervalo y su cola de entrega webhook.

## Requisitos de validación antes de producción

1. Ejecutar el workflow de Windows con PostgreSQL 19.
2. Instalar el MSI en una máquina Windows limpia con prerrequisitos.
3. Probar arranque, Studio, selección de proyecto, SQL/CRUD, Storage, Auth/RLS, informes y SMTP.
4. Hacer una descarga del informe y comprobar que el código de un solo uso falla al reutilizarse.
5. Restaurar un backup en una base aislada.
6. Revisar seguridad multiusuario y exposición de secretos antes de habilitar acceso remoto.

# DragonBase · Objetivo de funcionalidad 70%

## Qué significa el porcentaje

El 70% es una meta de cobertura funcional de DragonBase 1.0 para **uso local de desarrollo**, no una afirmación de paridad con Supabase/Firebase ni de disponibilidad comercial. Se alcanza cuando los flujos siguientes están implementados y pasan la suite local de aceptación.

## Flujos ponderados

| Área | Peso | Criterio de aceptación |
|---|---:|---|
| PostgreSQL 19 nativo y control plane | 15% | Health, conexión, cuentas segregadas y tablas de control. |
| Aprovisionamiento de proyectos | 15% | Crear/listar/eliminar proyecto y base independiente. |
| Database Explorer | 15% | Catálogo, estructura, filas paginadas e INSERT/UPDATE/DELETE. |
| SQL Studio | 15% | SELECT/INSERT/UPDATE/DELETE/DDL de proyecto, límites y bloqueo de administración de cluster. |
| API REST + API Keys | 10% | Clave pública/servicio, scopes, revocación/expiración y CRUD. |
| Authentication | 8% | Signup/login, JWT, refresh rotativo y revocación. |
| Seguridad RLS | 8% | Default-deny, política owner, aislamiento entre usuarios y fail-closed si RLS se desactiva. |
| Storage + Document DB | 6% | Bucket privado, carga/descarga por propietario y documentos aislados. |
| Realtime + migraciones + auditoría | 4% | Tickets de un solo uso para service key o plataforma (owner/admin/developer), migración con checksum y eventos auditados. |
| SDK/CLI, respaldo y Windows/GitHub | 4% | SDK/CLI básico, respaldo local, workflow CI y empaquetado. |

## Evidencia ya reportada en el equipo de Leonardo

- PostgreSQL 19 nativo conectado en 127.0.0.1:5432.
- Usuario `dragonbase_app` autenticado con privilegios limitados.
- Usuario `dragonbase_provisioner` separado para aprovisionamiento.
- Base de control y cinco tablas administrativas existentes; migración 001 aplicada.
- Proyecto `DragonBase Prueba` creado desde Studio con base separada.
- SQL Studio ejecutó SELECT, INSERT, UPDATE y DELETE reales.
- Database Explorer mostró tabla real; inserción y edición visual reportadas correctas.
- Registros permanecieron tras reinicio del runtime, según la comprobación compartida.

## Lo que falta para declarar la meta 70%

1. Ejecutar `PRUEBA_PLATAFORMA.bat` en el equipo local y obtener la prueba integral sin omisiones.
2. Verificar RLS y aislamiento de usuarios, Auth/refresh, Storage privado, Document DB, tickets Realtime y migraciones sobre PostgreSQL 19.
3. Revisar el informe y corregir cualquier fallo detectado.
4. Repetir la suite y conservar el informe de aceptación.

## Capacidades multiusuario añadidas después de esta matriz

- Plataforma de identidad y organizaciones en `/platform`, con verificación, recuperación, MFA, memberships, invitaciones y proyectos por organización.
- Endpoints project-scoped autorizan JWT de plataforma solo con membresía owner/admin/developer; la llave global queda para operaciones de clúster.
- Rate limits persistidos en PostgreSQL, tickets Realtime de plataforma con control de membresía y Webhook worker firmado con reintentos.
- Realtime público de SDK continúa limitado a Service API Key; el ticket de Platform se limita a administradores de proyecto porque las notificaciones no transportan filas y no sustituyen la RLS de datos.

## Límites conocidos

- Edge Functions, scheduler general y push notifications no son servicios terminados de esta entrega; no son requisitos para el aislamiento multiusuario inicial.
- No existe alta disponibilidad ni failover automático. El paquete Server es de un solo nodo y requiere backup externo cifrado, monitoreo y pruebas de restauración antes de cargas críticas.
- La matriz 70% mide capacidades funcionales de desarrollo local; no debe usarse como porcentaje de preparación comercial o de seguridad pública.

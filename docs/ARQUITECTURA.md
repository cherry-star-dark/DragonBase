# Arquitectura DragonBase · PostgreSQL 19 nativo

DragonBase Studio es una aplicación local de administración. El runtime de Windows conecta con un servicio PostgreSQL 19 instalado en el equipo y una API FastAPI que escucha solo en `127.0.0.1:8765`.

## Componentes

- **Studio:** HTML/CSS/JavaScript existente, con tema negro/grafito y acento rojo cereza. Consume la API local; no conecta directamente a PostgreSQL.
- **DragonBase API:** FastAPI + Psycopg 3. Usa `dragonbase_app` para operaciones normales y `dragonbase_provisioner` para crear/borrar bases y roles de proyectos.
- **Control plane:** `dragonbase_control`, esquema `control`, contiene proyectos, claves API (solo hash), settings, migraciones, auditoría y servicios Auth/Storage/Realtime.
- **Bases de proyecto:** cada proyecto recibe una base de datos PostgreSQL independiente. Las tablas de usuario se crean con el login app y RLS se habilita y fuerza con políticas por defecto denegadas.
- **Storage:** archivos persistidos bajo `%LOCALAPPDATA%\DragonBase\storage`.
- **Backups:** volcados de cluster bajo `%LOCALAPPDATA%\DragonBase\backups`.

## Cuentas de PostgreSQL

- `postgres`: administración manual del servidor; no se configura dentro del Studio.
- `dragonbase_app`: login limitado, NOINHERIT y NOBYPASSRLS para consultas al plano de control y operaciones CRUD en bases de proyecto.
- `dragonbase_provisioner`: login separado con `CREATEDB` y `CREATEROLE`, `NOINHERIT`, sin `SUPERUSER`, `BYPASSRLS` ni `REPLICATION`; solo se guarda en el archivo `.env` local protegido y nunca se envía al navegador. PostgreSQL concede al creador no-superusuario ADMIN OPTION sobre los roles que crea; DragonBase no añade membresía `SET ROLE` adicional.
- `db_runtime_<id>`: roles derivados por proyecto para peticiones con API Keys.

## Seguridad y límites

El servidor PostgreSQL escucha localmente. La API local exige una llave administrativa. Los secretos se guardan en `%LOCALAPPDATA%\DragonBase\.env` y no deben subirse a GitHub. No se debe compartir `dragonbase_provisioner` ni la llave de administración.

Los roles públicos no reciben acceso automático a tablas de usuario. RLS se habilita y fuerza por tabla. El propietario del proyecto debe crear políticas explícitas. El panel local usa una conexión administrativa autenticada para inspección y SQL Studio; el tráfico de cliente usa roles runtime separados.

Esta versión no ofrece alta disponibilidad, replicación multi-nodo, CDN ni un servicio hospedado. Para acceso remoto se necesitarán TLS, un gateway desplegado y una política de exposición controlada.

## Plataformas de escritorio

- **Windows PC:** PostgreSQL 19 x64 nativo como servicio, Python 3.15 x64 y DragonBase API/Studio local. El instalador Windows Installer MSI (WiX 7) instala la aplicación y el launcher, pero no integra PostgreSQL ni Python.

## Desarrollo y CI

GitHub Actions prepara PostgreSQL 19 temporal en un runner Windows para ejecutar las pruebas y, si pasan, compila únicamente el instalador de Windows.

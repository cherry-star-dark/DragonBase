-- Ejecutar conectado a la base postgres como superusuario postgres.
-- Después, en psql, establecer el secreto sin escribirlo en un archivo:
--   \\password dragonbase_provisioner
-- La cuenta se usa solo desde el backend local para crear/eliminar bases y roles
-- runtime de proyectos. No se expone al navegador ni al SDK cliente.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dragonbase_provisioner') THEN
        CREATE ROLE dragonbase_provisioner
            LOGIN CREATEDB CREATEROLE NOSUPERUSER NOINHERIT NOREPLICATION NOBYPASSRLS;
    END IF;
END $$;

ALTER ROLE dragonbase_provisioner
    WITH LOGIN CREATEDB CREATEROLE NOSUPERUSER NOINHERIT NOREPLICATION NOBYPASSRLS;

GRANT CONNECT ON DATABASE postgres TO dragonbase_provisioner;
GRANT CONNECT ON DATABASE dragonbase_control TO dragonbase_app;

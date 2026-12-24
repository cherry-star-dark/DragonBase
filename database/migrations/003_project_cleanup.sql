-- DragonBase project cleanup: narrow SECURITY DEFINER routine.
-- Ejecutar conectado a dragonbase_control como postgres.
-- dragonbase_app receives EXECUTE only; it does not receive table-wide DELETE.

BEGIN;

CREATE OR REPLACE FUNCTION control.delete_project_metadata(target_project_id UUID)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, control
AS $dragonbase_cleanup$
DECLARE
    removed_count BIGINT;
BEGIN
    -- Delete dependent rows first. This also supports installations whose
    -- original FK constraints were created without ON DELETE CASCADE.
    DELETE FROM control.auth_sessions WHERE project_id = target_project_id;
    DELETE FROM control.storage_objects WHERE project_id = target_project_id;
    DELETE FROM control.realtime_tickets WHERE project_id = target_project_id;
    DELETE FROM control.webhooks WHERE project_id = target_project_id;
    DELETE FROM control.auth_users WHERE project_id = target_project_id;
    DELETE FROM control.storage_buckets WHERE project_id = target_project_id;
    DELETE FROM control.project_api_keys WHERE project_id = target_project_id;
    DELETE FROM control.project_settings WHERE project_id = target_project_id;
    DELETE FROM control.schema_migrations WHERE project_id = target_project_id;

    -- Preserve the audit trail while detaching its project reference.
    UPDATE control.audit_logs
       SET project_id = NULL
     WHERE project_id = target_project_id;

    DELETE FROM control.projects WHERE id = target_project_id;
    GET DIAGNOSTICS removed_count = ROW_COUNT;
    RETURN removed_count > 0;
END;
$dragonbase_cleanup$;

REVOKE ALL ON FUNCTION control.delete_project_metadata(UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION control.delete_project_metadata(UUID) TO dragonbase_app;

COMMIT;

SELECT pg_catalog.set_config('spaceworks.rollback_name', :'name', true),
       pg_catalog.set_config('spaceworks.rollback_oid', :'oid', true),
       pg_catalog.set_config('spaceworks.rollback_uuid', :'uuid', true);
DO $rollback$
BEGIN
    IF current_database() <> current_setting('spaceworks.rollback_name') OR
       (SELECT oid::text FROM pg_database WHERE datname = current_database()) <> current_setting('spaceworks.rollback_oid') THEN
        RAISE EXCEPTION 'Wrong rollback database';
    END IF;
    IF current_setting('spaceworks.rollback_uuid') <> '' THEN
        IF (SELECT database_uuid::text FROM public.backup_deploymentdatabaseidentity WHERE id = 1)
               IS DISTINCT FROM current_setting('spaceworks.rollback_uuid') THEN
            RAISE EXCEPTION 'Wrong rollback database UUID';
        END IF;
    END IF;
    IF EXISTS (SELECT FROM pg_namespace WHERE nspname !~ '^pg_'
               AND nspname NOT IN ('information_schema', 'public', 'spaceworks_analytics',
                                   'spaceworks_analytics_platform', 'spaceworks_analytics_admin', 'spaceworks_rollback')) THEN
        RAISE EXCEPTION 'Unexpected schema in rollback database';
    END IF;
    IF EXISTS (SELECT FROM pg_stat_activity WHERE datname = current_database()
               AND pid <> pg_backend_pid() AND (backend_type = 'client backend' OR backend_type IS NULL)) THEN
        RAISE EXCEPTION 'Other clients are still connected to the rollback database';
    END IF;
END;
$rollback$;
DROP SCHEMA IF EXISTS spaceworks_analytics, spaceworks_analytics_platform, spaceworks_analytics_admin, spaceworks_rollback, public CASCADE;
CREATE SCHEMA public AUTHORIZATION pg_database_owner;
GRANT USAGE ON SCHEMA public TO PUBLIC;
COMMENT ON SCHEMA public IS 'standard public schema';

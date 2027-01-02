DO $rollback$
BEGIN
    IF to_regclass('public.django_migrations') IS NULL OR to_regclass('public.accounts_user') IS NULL THEN
        RAISE EXCEPTION 'Incomplete SpaceWorks rollback database';
    END IF;
    IF NOT EXISTS (SELECT FROM public.django_migrations) THEN
        RAISE EXCEPTION 'Backup has no migration history';
    END IF;
    IF current_setting('spaceworks.rollback_uuid') <> '' THEN
        IF (SELECT database_uuid::text FROM public.backup_deploymentdatabaseidentity WHERE id = 1)
               IS DISTINCT FROM current_setting('spaceworks.rollback_uuid') THEN
            RAISE EXCEPTION 'Backup belongs to a different database identity';
        END IF;
    END IF;
END;
$rollback$;

#!/usr/bin/env python3
"""Verify and restore the pre-update archive with the outside database's owner login."""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


def main(mode, name, oid, identity):
    sys.path.insert(0, "/app")
    os.environ["DATABASE_URL"] = os.environ.pop("SPACEWORKS_ROLLBACK_MAINTENANCE_URL")
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django
    django.setup()

    from django.conf import settings
    from apps.backup.cloud_database_tools import configuration_spec
    from apps.backup.postgres_client import run_client
    from config.cloud_database import connect_database

    tools = Path(__file__).parent
    spec = configuration_spec(settings.DATABASES["default"])
    database = connect_database(spec)
    try:
        with database.cursor() as cursor:
            cursor.execute("SELECT current_database(), d.oid::text, i.database_uuid::text, "
                           "current_user = pg_get_userbyid(d.datdba) "
                           "FROM pg_database d CROSS JOIN public.backup_deploymentdatabaseidentity i "
                           "WHERE d.datname = current_database() AND i.id = 1")
            if cursor.fetchone() != (name, oid, identity, True):
                raise ValueError("Outside database owner or identity differs")
            cursor.execute("SELECT nspname FROM pg_namespace WHERE nspname !~ '^pg_' AND nspname NOT IN "
                           "('information_schema', 'public', 'spaceworks_analytics', "
                           "'spaceworks_analytics_platform', 'spaceworks_analytics_admin', 'spaceworks_rollback')")
            if cursor.fetchone():
                raise ValueError("Outside database must be dedicated to SpaceWorks")
            cursor.execute("SHOW server_version_num")
            major = int(cursor.fetchone()[0]) // 10000
    finally:
        database.close()

    if mode == "snapshot":
        run_client("pg_dump", ["--format=custom", "--file=/rollback-current.dump"], spec=spec, major=major)
        return
    with TemporaryDirectory(prefix="spaceworks-rollback-") as directory:
        sql = Path(directory) / "restore.sql"
        run_client("pg_restore", ["--exit-on-error", f"--file={sql}", "/rollback.dump"], spec=spec, major=major)
        if not sql.stat().st_size:
            raise ValueError("Empty rollback SQL")
        if mode == "restore":
            run_client("psql", ["-X", "-1", "-v", "ON_ERROR_STOP=1", "-v", f"name={name}",
                               "-v", f"oid={oid}", "-v", f"uuid={identity}",
                               "-f", str(tools / "update-restore-reset.sql"), "-f", str(sql),
                               "-f", str(tools / "update-restore-check.sql")], spec=spec, major=major)


if __name__ == "__main__":
    try:
        if sys.argv[1:2] not in (["verify"], ["snapshot"], ["restore"]):
            raise ValueError("Unknown rollback step")
        main(*sys.argv[1:])
    except Exception:
        sys.exit("Outside database rollback refused. Check the direct owner connection, archive and database identity.")

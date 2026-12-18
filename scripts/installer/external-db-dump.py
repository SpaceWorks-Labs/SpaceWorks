#!/usr/bin/env python3
"""Pre-update dump of an outside database, run inside the backend container.

Uses the same version-matched pg_dump and validated connection transport as the in-app backup
(apps.backup.postgres_client picks the client by the server's major version and refuses a
transaction pooler). Writes /var/lib/spaceworks/ops/work/<name> and prints the database size.
"""
import os
import re
import sys

name = sys.argv[1]
if not re.fullmatch(r"pre-update-[0-9TZ]+-[0-9]+\.dump", name):
    sys.exit("Invalid dump name.")
os.environ["DATABASE_URL"] = os.environ.pop("SPACEWORKS_ROLLBACK_MAINTENANCE_URL")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django

django.setup()
from django.conf import settings
from django.db import connection

from apps.backup.cloud_database_tools import configuration_spec
from apps.backup.postgres_client import run_client

with connection.cursor() as cursor:
    cursor.execute("SELECT current_database(), d.oid, i.database_uuid, pg_database_size(d.oid), "
                   "current_user = pg_get_userbyid(d.datdba) FROM pg_database d "
                   "CROSS JOIN public.backup_deploymentdatabaseidentity i WHERE d.datname=current_database() AND i.id=1")
    database, oid, identity, size, is_owner = cursor.fetchone()
    if not is_owner or f"{database}|{oid}|{identity}" != sys.argv[2]:
        sys.exit("The owner connection does not match the active database.")
run_client("pg_dump", ["--format=custom", f"--file=/var/lib/spaceworks/ops/work/{name}"],
           spec=configuration_spec(settings.DATABASES["default"]))
print(size)

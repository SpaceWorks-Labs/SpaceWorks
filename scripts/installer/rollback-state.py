"""Capture and verify release rollback watermarks against the proven database."""

import gzip
import json
import os
from pathlib import Path
import re
from shutil import copyfileobj
import sys
from tempfile import TemporaryDirectory
from urllib.parse import quote
import uuid

from rollback_watermarks import PostUpdateActivity, UnclassifiedTables, arm, compare, snapshot


# Named in the refusal so an operator can tell where it stopped; never a value or a message.
STEP = "start"


def at(step):
    global STEP
    STEP = step


def prove_owner(cursor, name, oid, uuid):
    cursor.execute("SELECT current_database(), oid::text, current_user = pg_get_userbyid(datdba) "
                   "FROM pg_database WHERE datname = current_database()")
    if cursor.fetchone() != (name, oid, True):
        raise ValueError("Wrong rollback database or owner")
    if uuid:
        cursor.execute("SELECT database_uuid::text FROM public.backup_deploymentdatabaseidentity WHERE id = 1")
        if cursor.fetchone() != (uuid,):
            raise ValueError("Wrong rollback database UUID")


def configure_owner(name):
    from urllib.parse import urlsplit, urlunsplit

    outside = os.environ.get("SW_ROLLBACK_OWNER_URL")
    if outside:
        os.environ["DATABASE_URL"] = outside
        return
    user = quote(os.environ["SW_ROLLBACK_OWNER_USER"], safe="")
    password = quote(os.environ["SW_ROLLBACK_OWNER_PASSWORD"], safe="")
    os.environ["DATABASE_URL"] = urlunsplit(("postgresql", f"{user}:{password}@db:5432", f"/{name}", "", ""))


def dump_with_snapshot(cursor, spec, backup, *, major=None):
    from apps.backup.postgres_client import run_client

    cursor.execute("SELECT pg_export_snapshot()")
    snapshot_id = cursor.fetchone()[0]
    state = snapshot(cursor, backup)
    destination = Path("/rollback-backup")
    if backup.endswith(".sql.gz"):
        with TemporaryDirectory() as work:
            raw = Path(work) / "backup.sql"
            run_client("pg_dump", [f"--snapshot={snapshot_id}", f"--file={raw}"], spec=spec, major=major)
            with raw.open("rb") as source, gzip.open(destination, "wb") as target:
                copyfileobj(source, target)
    elif backup.endswith(".dump"):
        run_client("pg_dump", [f"--snapshot={snapshot_id}", "--format=custom", f"--file={destination}"],
                   spec=spec, major=major)
    else:
        raise ValueError("Invalid rollback archive format")
    print(json.dumps(state))


# One row per message handed to a provider, each channel once.
SENT_TABLES = ("integrations_emaillog", "integrations_messagingdelivery", "integrations_notificationdeliverylog",
               "notifications_memberpushdelivery")


def sent_since(cursor, backup):
    """Messages sent after the update began, by the time in the backup's name (UTC)."""
    stamp = re.search(r"\d{8}T\d{6}Z", backup)
    if not stamp:
        return 0
    total = 0
    for table in SENT_TABLES:
        cursor.execute("SELECT to_regclass(%s)", ["public." + table])
        if cursor.fetchone()[0]:
            cursor.execute(f"SELECT count(*) FROM public.{table} WHERE sent_at >= "
                           "to_timestamp(%s, 'YYYYMMDD\"T\"HH24MISS\"Z\"')::timestamp AT TIME ZONE 'UTC'",
                           [stamp.group()])
            total += cursor.fetchone()[0]
    return total


def rotate_session_authority(cursor, backup):
    from django.apps import apps
    from django.contrib.sessions.models import Session
    from apps.audit.models import AuditLog
    from apps.audit.services import record

    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

    action = "rollback.session_authority_rotated"
    if AuditLog.objects.filter(action=action, meta__backup=backup).exists():
        return
    recovery = apps.get_model("backup", "DeploymentRecoveryState").load()
    recovery.auth_generation = uuid.uuid4()
    recovery.save(update_fields=["auth_generation"])
    Session.objects.all().delete()
    BlacklistedToken.objects.bulk_create(
        [BlacklistedToken(token_id=token_id) for token_id in OutstandingToken.objects.values_list("pk", flat=True)],
        ignore_conflicts=True,
    )
    cursor.execute("SELECT to_regclass('public.accounts_devicegrant')")
    if cursor.fetchone()[0]:
        cursor.execute("UPDATE accounts_devicegrant SET status = 'revoked', revoked_at = now() WHERE status = 'active'")
        cursor.execute("UPDATE accounts_devicerefreshfamily SET revoked_at = now() WHERE revoked_at IS NULL")
    record(None, action, meta={"backup": backup})


def main(action, name, oid, identity, backup):
    at("read the owner settings")
    configure_owner(name)
    sys.path.insert(0, "/app")
    if action in {"backup", "compare-backup", "compare", "migrations"}:
        # In the 0.9.3 transition the selected image connects to the old schema
        # without loading Django settings from the legacy environment.
        at("load the database tools")
        from config.cloud_database.connection import connect_database, database_spec

        if not identity and (os.environ.get("SW_ROLLBACK_OWNER_URL") or not backup.startswith("pre-h1-")):
            raise ValueError("Legacy rollback requires the bundled database")
        spec = database_spec(
            os.environ["DATABASE_URL"],
            managed=os.environ.get("SPACEWORKS_DEPLOYMENT_MODE") == "managed",
            statement_timeout_ms=3600000,
        )
        at("connect to the database")
        with connect_database(spec, autocommit=False) as database, database.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            at("prove the database owner")
            prove_owner(cursor, name, oid, identity)
            at({"backup": "dump and snapshot", "migrations": "read the migrations"}.get(action, "compare"))
            cursor.execute("SET LOCAL row_security = off; SET LOCAL TIME ZONE 'UTC'; SET LOCAL DateStyle = 'ISO, YMD'")
            if action == "migrations":
                cursor.execute("SELECT count(*), coalesce(max(id), 0) FROM public.django_migrations")
                print("%s|%s" % cursor.fetchone())
            elif action == "backup":
                dump_with_snapshot(cursor, spec, backup, major=database.server_version // 10000)
            else:
                baseline = json.loads(Path("/rollback-input.json").read_text(encoding="utf-8"))
                try:
                    if action == "compare":
                        compare(cursor, baseline["checkpoint"], backup, guarded=True)
                    else:
                        compare(cursor, baseline, backup)
                except PostUpdateActivity as refusal:
                    refusal.sent = sent_since(cursor, backup)
                    raise
        return

    at("load the application")
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django
    django.setup()
    from django.apps import apps
    from django.db import connection, transaction

    with transaction.atomic(), connection.cursor() as cursor:
        at("prove the database owner")
        prove_owner(cursor, name, oid, identity)
        at("arm the write guard" if action == "arm" else "rotate the sessions")
        cursor.execute("SET LOCAL row_security = off")
        if action == "arm":
            cursor.execute("SET LOCAL lock_timeout = '5s'; SET LOCAL TIME ZONE 'UTC'; SET LOCAL DateStyle = 'ISO, YMD'")
            state = arm(cursor, backup, apps)
        elif action == "rotate":
            rotate_session_authority(cursor, backup)
        else:
            raise ValueError("Unknown rollback state action")
    if action == "arm":
        print(json.dumps(state))


def report_refusal(action, refusal):
    """One fixed sentence with the table names; the update also records them (stdout)."""
    names = ", ".join(refusal.tables) or "unknown"
    if isinstance(refusal, UnclassifiedTables):
        kind = "unclassified"
        print(f"rollback_unclassified_tables: This release does not know these tables and cannot guard them: "
              f"{names}. Nothing was written to them. Roll forward with a fixed release instead.", file=sys.stderr)
    else:
        kind = "writes"
        sent = getattr(refusal, "sent", 0)
        noun = "message was" if sent == 1 else "messages were"
        told = f" {sent} {noun} sent after the update." if sent else ""
        print(f"rollback_post_update_activity: Post-update activity exists (tables: {names}).{told} "
              "Roll forward with a fixed release instead.", file=sys.stderr)
    if action in {"arm", "compare-backup"}:
        print(f"{kind}|{','.join(refusal.tables)}")
    return 65


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except PostUpdateActivity as refusal:
        sys.exit(report_refusal(sys.argv[1], refusal))
    except Exception as error:
        # One fixed sentence, never the exception's own text.
        hint = (" Only PostgreSQL 16 and 17 servers are supported."
                if type(error).__name__ == "PostgresClientUnavailable" else "")
        sys.exit("rollback_state_unverified: Could not verify the database rollback state "
                 f"(step: {STEP}; error: {type(error).__name__}).{hint}")

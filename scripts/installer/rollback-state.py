"""Compare live authority and money against a snapshot taken before the rollback backup."""

import gzip
import hashlib
import json
import os
from pathlib import Path
import sys
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from urllib.parse import quote


MEMBERSHIP = "makerspaces_makerspacemembership"
USER = "accounts_user"
API_CLIENT = "apiclients_apiclient"
ORG_MEMBER = "organizations_organizationmembership"
ROLE = "makerspaces_makerspacerole"
SETTINGS_GRANT = "makerspaces_modulesettingsgrant"
MEMBERSHIP_LINKS = {
    "makerspaces_membershipadditionalrole": ("membership_id", "role_id"),
    "machines_membershipmachinetypescope": ("membership_id", "machine_type_id"),
    "machines_membershipmachinescope": ("membership_id", "machine_id"),
    "makerspaces_staffunitscope": ("membership_id", "unit_id"),
}
REVOKABLE = {
    SETTINGS_GRANT: ("makerspace_id", "module", "grantee_id"),
    "apiclients_personalaccesstoken": ("user_id", "makerspace_id", "scopes", "expires_at"),
    "makerspaces_stationoperatorlease": ("actor_id", "makerspace_id", "expires_at"),
    "machines_machineaccessgrant": ("makerspace_id", "machine_id", "machine_type_id", "member_id", "expires_at"),
    "accounts_staffinvitation": ("account_id", "makerspace_id", "accepted_at", "expires_at"),
}
USER_PERMISSION_LINKS = {
    "accounts_user_groups": ("user_id", "group_id"),
    "accounts_user_user_permissions": ("user_id", "permission_id"),
}
AUTHORITY = {
    USER: ("is_active", "is_staff", "is_superuser", "role", "account_kind", "staff_makerspace_id",
           "access_status", "restriction_reason", "credential_generation"),
    MEMBERSHIP: ("user_id", "makerspace_id", "track", "status", "role", "assigned_role_id", "revoked_at",
                 "revocation_reason", "can_refer", "can_verify"),
    API_CLIENT: ("client_id", "makerspace_id", "is_active", "scopes", "allowed_origins", "updated_at"),
    "apiclients_oauthappregistration": ("application_id", "makerspace_id", "is_active", "allowed_scopes"),
    "apiclients_oauthconsent": ("user_id", "application_id", "scopes", "granted_at"),
    ORG_MEMBER: ("user_id", "organization_id", "status", "granted_actions", "governance_actions"),
    "organizations_organizationmakerspace": ("organization_id", "makerspace_id", "relationship"),
    ROLE: ("makerspace_id", "slug", "granted_actions"),
    **{table: (*fields, "revoked_at") for table, fields in REVOKABLE.items()},
    **MEMBERSHIP_LINKS,
    **USER_PERMISSION_LINKS,
}
MONEY = (
    "payments_payment", "payments_refund", "payments_manualsettlement", "payments_settlementconfirmation",
    "payments_refundcase", "payments_paymentcaptureflag", "payments_processedstripeevent",
    "payments_paymentdispute", "payments_paymentdisputeevent", "payments_ledgerentry", "payments_paymentdocument",
)


def rows(cursor, table, fields=None):
    # Table names come only from the constants above.
    cursor.execute("SELECT to_regclass(%s)", [f"public.{table}"])
    if cursor.fetchone()[0] is None:
        return
    cursor.execute(f"SELECT to_jsonb(source_row)::text FROM public.{table} AS source_row ORDER BY id")
    while batch := cursor.fetchmany(500):
        for (value,) in batch:
            row = json.loads(value, parse_float=str)
            yield row if fields is None else {key: row[key] for key in ("id", *fields) if key in row}


def fingerprint(row):
    return hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()


def snapshot(cursor):
    authority = {table: {str(row["id"]): row for row in rows(cursor, table, fields)}
                 for table, fields in AUTHORITY.items()}
    money = {}
    for table in MONEY:
        digests = {}
        columns = []
        for row in rows(cursor, table):
            columns = sorted(row)
            digests[str(row["id"])] = fingerprint(row)
        money[table] = {"columns": columns, "digests": digests}
    return {"authority": authority, "money": money}


def authority_delta(cursor, baseline):
    for table, fields in AUTHORITY.items():
        previous = baseline[table]
        current = {str(row["id"]): row for row in rows(cursor, table, fields)}
        for key, before in previous.items():
            after = current.get(key)
            if after is None or any(after.get(field) != before[field] for field in before if field in after):
                yield {"table": table, "before": before, "after": after}
        if table in MEMBERSHIP_LINKS:
            for key in current.keys() - previous.keys():
                after = current[key]
                if str(after["membership_id"]) in baseline[MEMBERSHIP]:
                    yield {"table": table, "before": None, "after": after}


def money_delta(cursor, baseline):
    for table in MONEY:
        columns, digests = (baseline[table][key] for key in ("columns", "digests"))
        seen = set()
        for row in rows(cursor, table):
            key = str(row["id"])
            seen.add(key)
            comparable = {field: row[field] for field in columns if field in row}
            if key not in digests or fingerprint(comparable) != digests[key]:
                yield {"table": table, "id": row["id"], "row": row, "status": "open"}
        for key in sorted(digests.keys() - seen):
            yield {"table": table, "id": int(key), "row": None, "status": "open"}


def compare(cursor, baseline, backup):
    return {"schema": 1, "backup": backup,
            "authority": list(authority_delta(cursor, baseline["authority"])),
            "reconciliation": list(money_delta(cursor, baseline["money"]))}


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


def dump_with_snapshot(cursor, database, backup):
    from apps.backup.cloud_database_tools import configuration_spec
    from apps.backup.postgres_client import run_client

    cursor.execute("SELECT pg_export_snapshot()")
    snapshot_id = cursor.fetchone()[0]
    state = snapshot(cursor)
    destination = Path("/rollback-backup")
    spec = configuration_spec(database)
    if backup.endswith(".sql.gz"):
        with TemporaryDirectory() as work:
            raw = Path(work) / "backup.sql"
            run_client("pg_dump", [f"--snapshot={snapshot_id}", f"--file={raw}"], spec=spec)
            with raw.open("rb") as source, gzip.open(destination, "wb") as target:
                copyfileobj(source, target)
    elif backup.endswith(".dump"):
        run_client("pg_dump", [f"--snapshot={snapshot_id}", "--format=custom", f"--file={destination}"], spec=spec)
    else:
        raise ValueError("Invalid rollback archive format")
    print(json.dumps(state))


def main(action, name, oid, uuid, backup):
    configure_owner(name)
    sys.path.insert(0, "/app")
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django
    django.setup()
    from django.db import connection, transaction

    with transaction.atomic(), connection.cursor() as cursor:
        if action != "apply":
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        prove_owner(cursor, name, oid, uuid)
        if action == "backup":
            dump_with_snapshot(cursor, connection.settings_dict, backup)
        elif action == "compare":
            baseline = json.loads(Path("/rollback-input.json").read_text(encoding="utf-8"))
            print(json.dumps(compare(cursor, baseline, backup)))
        elif action == "apply":
            from rollback_apply import apply
            report = json.loads(Path("/rollback-input.json").read_text(encoding="utf-8"))
            if (report["schema"], report["backup"]) != (1, backup):
                raise ValueError("Rollback report identity differs")
            apply(cursor, report)
        else:
            raise ValueError("Unknown rollback state action")


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except Exception:
        sys.exit("rollback_state_unverified: Could not prove or preserve the database rollback state.")

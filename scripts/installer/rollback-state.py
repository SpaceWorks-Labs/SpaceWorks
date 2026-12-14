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
OAUTH_APP = "oauth2_provider_application"
OAUTH_CREDENTIALS = {
    "oauth2_provider_accesstoken": ("application_id", "user_id", "token", "expires", "scope"),
    "oauth2_provider_refreshtoken": ("application_id", "user_id", "token", "revoked", "access_token_id"),
    "oauth2_provider_grant": ("application_id", "user_id", "code", "expires", "scope"),
}
CREDENTIAL_FIELDS = {"token", "code", "client_secret", "secret_encrypted", "previous_secret_encrypted", "token_digest"}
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
    "apiclients_personalaccesstoken": ("user_id", "makerspace_id", "scopes", "expires_at", "token_digest", "mfa_claims"),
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
    API_CLIENT: ("client_id", "makerspace_id", "is_active", "scopes", "allowed_origins", "updated_at",
                 "secret_encrypted", "previous_secret_encrypted", "previous_secret_valid_until", "client_type"),
    OAUTH_APP: ("client_id", "client_type", "client_secret", "redirect_uris", "authorization_grant_type"),
    **OAUTH_CREDENTIALS,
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
            if fields is None:
                yield row
            else:
                yield {key: fingerprint(row[key]) if key in CREDENTIAL_FIELDS else row[key]
                       for key in ("id", *fields) if key in row}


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
        previous = baseline.get(table, {})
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


def capture_amount(cursor, row):
    # With capture flags off, a mismatch is still recorded in the settlement audit.
    cursor.execute(
        "SELECT (meta->>'captured_minor')::bigint, meta->>'captured_currency' FROM audit_auditlog "
        "WHERE makerspace_id = %s AND target_type = 'payments.payment' AND target_id = %s "
        "AND action = 'payment.paid_online' AND meta @> %s::jsonb "
        "ORDER BY id DESC LIMIT 1",
        [row["makerspace_id"], str(row["id"]), json.dumps({"capture_mismatch": True})],
    )
    match = cursor.fetchone()
    return dict(zip(("captured_minor", "captured_currency"), match)) if match else None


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
    authority = list(authority_delta(cursor, baseline["authority"]))
    reconciliation = list(money_delta(cursor, baseline["money"]))
    for item in reconciliation:
        row = item["row"]
        if item["table"] == "payments_payment" and row and row["status"] == "paid_online":
            amount = capture_amount(cursor, row)
            if amount is not None:
                row["rollback_capture_amount"] = amount
    return {"schema": 1, "backup": backup,
            "oauth_snapshot": OAUTH_CREDENTIALS.keys() <= baseline["authority"].keys(),
            "authority": authority, "reconciliation": reconciliation}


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
    state = snapshot(cursor)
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


def backup_legacy(name, oid, backup):
    # Run in the selected new image, but connect to the old Compose database without
    # loading new Django settings against the legacy environment or schema.
    from config.cloud_database.connection import connect_database, database_spec

    spec = database_spec(os.environ["DATABASE_URL"], mode="direct")
    with connect_database(spec, autocommit=False) as database, database.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        prove_owner(cursor, name, oid, "")
        dump_with_snapshot(cursor, spec, backup, major=database.server_version // 10000)


def main(action, name, oid, uuid, backup, report_digest=""):
    configure_owner(name)
    sys.path.insert(0, "/app")
    if action == "backup" and not uuid:
        if os.environ.get("SW_ROLLBACK_OWNER_URL") or not (backup.startswith("pre-h1-") and backup.endswith(".dump")):
            raise ValueError("Legacy rollback backup requires the bundled database")
        backup_legacy(name, oid, backup)
        return
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django
    django.setup()
    from django.db import connection, transaction

    with transaction.atomic(), connection.cursor() as cursor:
        if action not in {"apply", "reconcile"}:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        prove_owner(cursor, name, oid, uuid)
        if action == "backup":
            from apps.backup.cloud_database_tools import configuration_spec
            dump_with_snapshot(cursor, configuration_spec(connection.settings_dict), backup)
        elif action == "compare":
            baseline = json.loads(Path("/rollback-input.json").read_text(encoding="utf-8"))
            print(json.dumps(compare(cursor, baseline, backup)))
        elif action == "apply":
            from rollback_apply import apply
            report = json.loads(Path("/rollback-input.json").read_text(encoding="utf-8"))
            if (report["schema"], report["backup"]) != (1, backup):
                raise ValueError("Rollback report identity differs")
            apply(cursor, report)
        elif action == "reconcile":
            from rollback_money import replay

            content = Path("/rollback-input.json").read_bytes()
            if hashlib.sha256(content).hexdigest() != report_digest:
                raise ValueError("Reconciliation report does not match its seal")
            report = json.loads(content)
            if (report["schema"], report["backup"]) != (1, backup):
                raise ValueError("Rollback report identity differs")
            replay(cursor, report, report_digest)
        else:
            raise ValueError("Unknown rollback state action")
    if action == "reconcile":
        print(report_digest)


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except Exception:
        sys.exit("rollback_state_unverified: Could not prove or preserve the database rollback state.")

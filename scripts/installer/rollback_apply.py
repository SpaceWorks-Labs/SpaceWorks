"""Recover access restrictions and queue money evidence in the restored release."""

import uuid

from django.apps import apps
from django.contrib.sessions.models import Session


def revoke_memberships(cursor, where, parameters):
    cursor.execute(
        "UPDATE makerspaces_makerspacemembership SET status = 'revoked', revoked_at = now(), "
        "revocation_reason = 'Access held after release rollback', can_verify = false, can_refer = false "
        f"WHERE status <> 'revoked' AND ({where})",
        parameters,
    )


def restrict_account(cursor, before, after):
    if after is None or not after["is_active"] or any(
        field in before and before[field] != after.get(field, before[field])
        for field in ("role", "is_staff", "is_superuser", "account_kind", "staff_makerspace_id")
    ):
        # Role sets can be incompatible across releases. Hold this account for review.
        cursor.execute("UPDATE accounts_user SET is_active = false WHERE id = %s", [before["id"]])
    elif after["access_status"] in {"restricted", "suspended"}:
        cursor.execute(
            "UPDATE accounts_user SET access_status = %s, restriction_reason = %s "
            "WHERE id = %s AND (access_status = 'active' OR %s = 'suspended')",
            [after["access_status"], after["restriction_reason"], before["id"], after["access_status"]],
        )
    if after is not None and before.get("credential_generation") != after.get("credential_generation"):
        cursor.execute("UPDATE accounts_user SET is_active = false WHERE id = %s", [before["id"]])


def replay_authority(cursor, change):
    before = change["before"]
    after = change["after"]
    table = change["table"]
    key = (before or after)["id"]
    if table == "accounts_user":
        restrict_account(cursor, before, after)
    elif table == "makerspaces_makerspacemembership":
        revoke_memberships(cursor, "id = %s AND user_id = %s AND makerspace_id = %s",
                           [key, before["user_id"], before["makerspace_id"]])
    elif table in {"makerspaces_membershipadditionalrole", "machines_membershipmachinetypescope",
                   "machines_membershipmachinescope", "makerspaces_staffunitscope"}:
        revoke_memberships(cursor, "id = %s", [(before or after)["membership_id"]])
    elif table == "makerspaces_makerspacerole":
        revoke_memberships(cursor, "assigned_role_id = %s AND makerspace_id = %s", [key, before["makerspace_id"]])
        cursor.execute("SELECT to_regclass('public.makerspaces_membershipadditionalrole')")
        if cursor.fetchone()[0]:
            revoke_memberships(cursor, "id IN (SELECT membership_id FROM makerspaces_membershipadditionalrole "
                               "WHERE role_id = %s)", [key])
    elif table == "apiclients_apiclient":
        cursor.execute("UPDATE apiclients_apiclient SET is_active = false WHERE id = %s AND client_id = %s",
                       [key, before["client_id"]])
    elif table == "organizations_organizationmembership":
        cursor.execute("UPDATE organizations_organizationmembership SET status = 'suspended' "
                       "WHERE id = %s AND user_id = %s AND organization_id = %s",
                       [key, before["user_id"], before["organization_id"]])
    elif table == "organizations_organizationmakerspace":
        cursor.execute("UPDATE organizations_organizationmembership SET status = 'suspended' "
                       "WHERE organization_id = %s", [before["organization_id"]])
    elif table == "apiclients_oauthappregistration":
        cursor.execute("UPDATE apiclients_oauthappregistration SET is_active = false WHERE id = %s", [key])
    elif table == "apiclients_oauthconsent":
        # Deny all sessions for this person until the disconnected app is reviewed.
        cursor.execute("UPDATE accounts_user SET is_active = false WHERE id = %s", [before["user_id"]])
    elif table in {"accounts_user_groups", "accounts_user_user_permissions"}:
        cursor.execute(f"DELETE FROM {table} WHERE id = %s AND user_id = %s", [key, before["user_id"]])
    elif table in {"makerspaces_modulesettingsgrant", "apiclients_personalaccesstoken",
                   "makerspaces_stationoperatorlease", "machines_machineaccessgrant", "accounts_staffinvitation"}:
        cursor.execute(f"UPDATE {table} SET revoked_at = now() WHERE id = %s AND revoked_at IS NULL", [key])
    else:
        raise ValueError("Unknown rollback authority row")
    return key


def rotate_session_authority(cursor):
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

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


def apply(cursor, report):
    from apps.audit.models import AuditLog
    from apps.audit.services import record

    backup = report["backup"]
    if AuditLog.objects.filter(action="rollback.session_authority_rotated", meta__backup=backup).exists():
        return
    for change in report["authority"]:
        key = replay_authority(cursor, change)
        record(None, "rollback.authority_replayed", target_type=change["table"],
               meta={"backup": backup, "row_id": key})
    # These open audit entries reference the private preserved records. No pending
    # settlement, refund or provider handle is manufactured in the restored ledger.
    for item in report["reconciliation"]:
        if item["status"] != "open":
            raise ValueError("Invalid rollback reconciliation item")
        record(None, "rollback.reconciliation_opened", target_type=item["table"],
               meta={"backup": backup, "row_id": item["id"], "status": "open"})
    rotate_session_authority(cursor)
    record(None, "rollback.session_authority_rotated", meta={"backup": backup})

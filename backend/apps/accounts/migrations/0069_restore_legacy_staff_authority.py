"""Restore the reviewed fixed-role grants captured by accounts 0032.

Like 0050, reversing the account conversion requires the pre-upgrade backup.
The reverse is a no-op because the source grants are consumed by this migration.
"""

from django.db import migrations
from django.db.models import Q

# Null-FK legacy mirrors can outlive the old enums. 0046 moved Print Manager
# memberships to Machine Manager. 0053 and 0092 projected handout roles to Handover.
LEGACY_ROLE_SLUGS = {"print_manager": "machine_manager", "guest_admin": "handover"}


def restore_membership(row, users, memberships, roles, additional_roles, machine_types, scopes):
    (membership_id, user_id, space_id, legacy_role, primary_id, primary_slug,
     additional_ids, additional_slugs, type_ids, status, receives_notifications) = row
    skipped = 0

    def warn(grant, grant_id, reason):
        nonlocal skipped
        skipped += 1
        print(f"WARNING legacy staff grant skipped: makerspace_id={space_id} user_id={user_id} "
              f"membership_id={membership_id} {grant}_id={grant_id or 0} reason={reason}")

    if not users.filter(pk=user_id, account_kind="member", is_superuser=False).exists():
        if primary_slug != "member":
            warn("primary_role", primary_id, "person_missing")
        for role_id in additional_ids:
            warn("additional_role", role_id, "person_missing")
        for type_id in type_ids:
            warn("machine_type", type_id, "person_missing")
        return skipped

    available = {role.slug: role for role in roles.filter(makerspace_id=space_id)}
    slug = primary_slug if primary_id is not None else LEGACY_ROLE_SLUGS.get(legacy_role, legacy_role)
    primary = available.get(slug)
    if slug != "member" and primary is None:
        warn("primary_role", primary_id, "role_missing_or_out_of_scope")
    if slug == "member":
        primary = None

    extras = []
    for role_id, slug in zip(additional_ids, additional_slugs, strict=True):
        role = available.get(slug)
        if role is None:
            warn("additional_role", role_id, "role_missing_or_out_of_scope")
        elif role.slug in {"member", "space_manager"} or (primary and primary.slug == "space_manager"):
            warn("additional_role", role_id, "role_cannot_combine")
        elif role == primary:
            warn("additional_role", role_id, "role_duplicates_primary")
        else:
            extras.append((role_id, role))

    # Retain surviving combinable grants even if the original primary was lost.
    if primary is None and extras:
        _, primary = extras.pop(0)
    staff = None
    if primary is not None:
        staff, _ = memberships.get_or_create(
            makerspace_id=space_id, user_id=user_id, track="staff",
            defaults={"assigned_role_id": primary.pk, "role": primary.legacy_role or "custom",
                      "status": status, "receives_notifications": receives_notifications},
        )
        if staff.assigned_role_id != primary.pk or staff.status != status:
            # An existing grant may reflect a newer decision, including revocation.
            warn("primary_role", primary.pk, "existing_staff_grant_differs")
            staff = None

    for role_id, role in extras:
        if staff is None:
            warn("additional_role", role_id, "no_matching_staff_membership")
        else:
            additional_roles.get_or_create(membership_id=staff.pk, role_id=role.pk)

    valid_types = set(machine_types.filter(pk__in=type_ids).filter(
        Q(makerspace_id=space_id) | Q(makerspace_id__isnull=True, is_builtin=True),
    ).values_list("pk", flat=True))
    for type_id in type_ids:
        if type_id not in valid_types:
            warn("machine_type", type_id, "machine_type_missing_or_out_of_scope")
        elif staff is None:
            warn("machine_type", type_id, "no_matching_staff_membership")
        else:
            scopes.get_or_create(membership_id=staff.pk, machine_type_id=type_id)
    return skipped


def restore_legacy_authority(apps, schema_editor):
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('accounts_legacy_authority_stash')")
        if cursor.fetchone()[0] is None:
            return

        def rows(label):
            return apps.get_model(label)._base_manager.using(connection.alias)

        users = rows("accounts.User")
        memberships = rows("makerspaces.MakerspaceMembership")
        roles = rows("makerspaces.MakerspaceRole").filter(is_default=True, is_protected=True)
        additional_roles = rows("makerspaces.MembershipAdditionalRole")
        machine_types = rows("machines.MachineType")
        scopes = rows("machines.MembershipMachineTypeScope")
        cursor.execute("""
            SELECT membership_id, user_id, makerspace_id, legacy_role, assigned_role_id, assigned_slug,
                   additional_role_ids, additional_slugs, machine_type_ids, status, receives_notifications
            FROM accounts_legacy_authority_stash ORDER BY makerspace_id, user_id
        """)
        skipped = sum(restore_membership(row, users, memberships, roles, additional_roles, machine_types, scopes)
                      for row in cursor)
    schema_editor.execute("DROP TABLE accounts_legacy_authority_stash")
    if skipped:
        print(f"WARNING legacy staff grants skipped: count={skipped}")


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0068_clerk_sign_in_provider"),
        ("makerspaces", "0166_membership_application_file"),
        ("machines", "0044_downtime_tagout_kind"),
    ]

    operations = [migrations.RunPython(restore_legacy_authority, migrations.RunPython.noop)]

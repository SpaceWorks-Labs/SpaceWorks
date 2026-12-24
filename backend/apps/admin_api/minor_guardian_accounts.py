"""Which account is connected as a minor's guardian, as far as THIS viewer may read member data (decision 2291).

A stranger's account can be connected through a mistyped address, so staff must see whose account it is. The
address follows the member-data rules: blank for staff confined to a unit the guardian is not in. For a platform
superadmin without an open personal-data window `accounts/platform_tenant_pii.py` masks it with the other details.
"""
from apps.accounts import rbac
from apps.accounts.models import User
from apps.makerspaces.member_unit_scope import narrow_user_queryset
from apps.makerspaces.serializers_community import staff_minor_payload


def with_guardian_accounts(viewer, space, profiles):
    """The staff payload of each profile, with the connected account's address where the viewer may see it."""
    connected = {row.guardian_user_id for row in profiles if row.guardian_user_id is not None}
    readable = set(narrow_user_queryset(User.objects.filter(pk__in=connected), viewer, space.pk, "pk",
                                        rbac.Action.MANAGE_MEMBERS).values_list("pk", flat=True)) if connected else set()
    rows = []
    for profile in profiles:
        row = staff_minor_payload(profile)
        if profile.guardian_user_id in readable:
            row["guardian_account_email"] = profile.guardian_user.email
        rows.append(row)
    return rows

"""What the signed-in owner is asked to look at after "this wasn't me" (decision 2386). Reads only.

Only invitations of the unsafe time are listed: from the start of the activity until the click, and the latest click
counts. Nothing else shortens that time: whoever holds the account can change or reset the password. Names are shown
only for spaces whose staff the owner may manage today, and are masked as on the staff list; the other spaces are named
so that one of their managers can be asked. The roles are the ones held now, with the last time somebody else gave or
changed them. Removal is offered only where the staff revoke would allow it.
"""

from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import APIException, PermissionDenied

from apps.accounts import security_not_me_left as left

CHANGES = ("staff_role.granted", "staff_role.changed", "staff_role.restored")


def _periods(user):
    """``(start, end)`` of each unsafe time that a click of the last weeks recorded."""
    return [(parse_datetime(entry.meta["staff_since"]), entry.created_at) for entry in left._entries().filter(
        actor_id=user.pk, meta__has_key="staff_since", created_at__gte=timezone.now() - left.REVIEW_TIME)]


def _may_manage(user, row, membership):
    """The staff revoke's own rule, asked for today."""
    from apps.accounts.platform_authority import is_platform_superadmin
    from apps.accounts.staff_account_policy import require_authority
    from apps.makerspaces.staff_limits import staff_row_in_scope

    try:
        require_authority(user, row.makerspace)
    except (PermissionDenied, APIException):
        return False
    return is_platform_superadmin(user) or staff_row_in_scope(user, membership)


def _may_remove(user, membership):
    """Only the platform administrator removes a Space Manager."""
    from apps.accounts.constants import SPACE_MANAGER_ROLE
    from apps.accounts.platform_authority import is_platform_superadmin
    from apps.accounts.staff_account_policy import role_keys

    return is_platform_superadmin(user) or SPACE_MANAGER_ROLE not in role_keys(membership)


def _name(user, person, space_id):
    """As the staff list shows it: masked for a superadmin without a personal-data window."""
    from apps.accounts.pii_presentation import mask_data, pii_visible

    data = {"person": person.display_name or person.username}
    if not pii_visible(user, space_id):
        mask_data(data, ("person",))
    return data["person"]


def _roles(membership):
    from apps.accounts.rbac_roles import membership_roles

    return ", ".join(role.name for role in membership_roles(membership))


def _changed_at(user, membership, accepted_at):
    from apps.audit.models import AuditLog

    row = AuditLog.objects.filter(action__in=CHANGES, meta__membership_id=membership.pk, created_at__gt=accepted_at
                                  ).exclude(actor_id=user.pk).order_by("-created_at").first()
    return row.created_at if row else None


def invited_staff(user):
    periods = _periods(user)
    if not periods:
        return []
    shown, elsewhere = [], {}
    for row, held in left.given(user, min(start for start, _end in periods)):
        if not any(start <= row.created_at <= end for start, end in periods):
            continue
        place = {"makerspace_id": row.makerspace_id, "space": row.makerspace.name}
        if not _may_manage(user, row, held):
            elsewhere[row.makerspace_id] = {**place, "can_remove": False, "membership_id": None, "person": "",
                                            "role": "", "invited_at": None, "accepted_at": None, "changed_at": None}
            continue
        shown.append({**place, "can_remove": _may_remove(user, held), "membership_id": held.pk,
                      "person": _name(user, held.user, row.makerspace_id), "role": _roles(held),
                      "invited_at": row.created_at, "accepted_at": row.accepted_at,
                      "changed_at": _changed_at(user, held, row.accepted_at)})
    return shown + list(elsewhere.values())

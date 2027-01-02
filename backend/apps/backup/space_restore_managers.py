"""Whether a one-space restore leaves somebody who can manage the whole space (decision 2366).

The managers of the backup may have left since, and a manager named after the backup has to go before the restore. The
restore does not name anybody by itself: the preview says it, and a superadmin uses **Transfer ownership** afterwards.
"""

from apps.accounts.models import User
from apps.accounts.rbac_actions import Action, expand_implied_actions
from apps.accounts.staff_identity import person_q

MEMBERSHIP, ROLE = "makerspaces.MakerspaceMembership", "makerspaces.MakerspaceRole"
MORE_ROLES = "makerspaces.MembershipAdditionalRole"
LIMITS = ("makerspaces.StaffUnitScope", "groupings.StaffGroupingScope")


def nobody_manages(archive, changes):
    """True when no staff row that comes back active may change the settings of the whole space."""
    if not archive.carries(MEMBERSHIP):
        return False  # the live rows stay
    limited = {int(row["fields"]["membership"]) for label in LIMITS for row in archive.rows(label)}
    roles = {int(row["pk"]): row["fields"].get("granted_actions") or [] for row in archive.rows(ROLE)}
    more = {}
    for row in archive.rows(MORE_ROLES):
        more.setdefault(int(row["fields"]["membership"]), []).append(row["fields"]["role"])
    people = set()
    for row in archive.rows(MEMBERSHIP):
        pk = int(row["pk"])
        fields = {**row["fields"], **changes.get(MEMBERSHIP, {}).get(pk, {})}
        if fields["track"] != "staff" or fields["status"] != "active" or pk in limited:
            continue
        granted = {action for role in (fields["assigned_role"], *more.get(pk, ())) for action in roles.get(role, ())}
        if Action.MANAGE_MAKERSPACE in expand_implied_actions(granted):
            people.add(int(fields["user"]))
    return not (people and _somebody_active(archive, people))


def _somebody_active(archive, people):
    from .space_restore_merges import MergeFollow

    follow = MergeFollow(archive)
    return User.objects.filter(
        person_q(), pk__in=[follow.survivor(pk) for pk in people], is_active=True, access_status="active",
        is_tenant_dump_stub=False, is_walk_in=False, retired_at__isnull=True).exists()

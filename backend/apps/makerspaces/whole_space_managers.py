"""Who can change the settings of a space, and whether somebody still can when one of them goes (unit-scope-3 L1).

A manager limited to a unit (or to grouping values) cannot change space-wide settings, so they are no replacement for
one who is not limited. Account deletion, removal, demotion, suspension, a new limit and switching stored limits on
again all ask here. Suspended, disabled and retired people never count. A staff role has no end date.
"""

from django.utils.translation import gettext

from apps.accounts import rbac
from apps.accounts.rbac_roles import additional_roles_prefetch
from apps.accounts.staff_identity import person_q
from apps.makerspaces.models import MakerspaceMembership


def managers(space_id):
    """The staff rows whose holder can act as a manager of this space today, limited ones included."""
    rows = MakerspaceMembership.staff_tracks.filter(
        person_q("user__"), makerspace_id=space_id, status="active", user__is_active=True,
        user__access_status="active", user__is_tenant_dump_stub=False, user__is_walk_in=False,
        user__retired_at__isnull=True,
    ).select_related("user", "assigned_role").prefetch_related(additional_roles_prefetch()).order_by("pk")
    return [row for row in rows if rbac.Action.MANAGE_MAKERSPACE in rbac.actions_for_membership(row)]


def covers_whole_space(row):
    from apps.makerspaces.staff_limits import is_limited
    return not is_limited(row.user, row.makerspace_id)


def missing_after(row):
    """What the space would lack without this manager: "" (nothing), "whole" (only limited managers stay) or "any".

    When a limited manager goes, any other manager is enough: they could not change the settings either.
    """
    others = [other for other in managers(row.makerspace_id) if other.pk != row.pk]
    if not others:
        return "any"
    return "whole" if covers_whole_space(row) and not any(map(covers_whole_space, others)) else ""


def refuse_removal(row):
    """Refuse taking this manager away, also by a limit, when nobody could change the space's settings afterwards."""
    from apps.accounts.staff_account_policy import LAST_MANAGER, StaffRoleRefused
    missing = missing_after(row)
    if missing == "any":
        raise StaffRoleRefused(LAST_MANAGER, gettext(
            "This is the last active Space Manager. Make someone else Space Manager first."))
    if missing:
        raise StaffRoleRefused(LAST_MANAGER, gettext(
            "Only managers with a limit would be left, and they cannot change the settings of the space. "
            "First remove another manager's limit, or make someone else Space Manager for the whole space."))


def is_manager(row):
    return any(other.pk == row.pk for other in managers(row.makerspace_id))


def refuse_limit(row):
    """Before a limit is put on a staff row. A person who is limited already, or is no manager, changes nothing."""
    from apps.makerspaces.member_unit_scope import _org_confers
    if is_manager(row) and covers_whole_space(row) and not _org_confers(
            row.user, row.makerspace_id, rbac.Action.MANAGE_MAKERSPACE):
        refuse_removal(row)


def refuse_suspension(user, spaces):
    """Before an access status is taken away. The caller holds the locks of `spaces`. Disabling an account is the
    emergency way and stays possible (#110)."""
    from apps.accounts.staff_account_policy import LAST_MANAGER, StaffRoleRefused
    from apps.makerspaces.servability import is_servable
    open_spaces = {space.pk: space for space in spaces if is_servable(space)}
    for row in MakerspaceMembership.staff_tracks.filter(user=user, status="active", makerspace_id__in=open_spaces):
        if is_manager(row) and missing_after(row):
            raise StaffRoleRefused(LAST_MANAGER, gettext(
                "Nobody else could change the settings of %(space)s. First make someone else Space Manager for the "
                "whole space. In an emergency, disable the account instead.")
                % {"space": open_spaces[row.makerspace_id].name})


def refuse_switch_on(space, kinds):
    """Before stored limits start to apply (`kinds`: units, groupings). They may not limit every manager at once."""
    from apps.accounts.staff_account_policy import LAST_MANAGER, StaffRoleRefused
    from apps.groupings.models import StaffGroupingScope
    from apps.makerspaces.member_unit_scope import _org_confers
    from apps.makerspaces.models_member_units import StaffUnitScope
    if not kinds:
        return
    limited = set()
    for kind, model in (("units", StaffUnitScope), ("groupings", StaffGroupingScope)):
        if kind in kinds:
            limited.update(model.objects.filter(makerspace_id=space.pk).values_list("membership_id", flat=True))
    whole = [row for row in managers(space.pk) if covers_whole_space(row)] if limited else []
    if whole and all(row.pk in limited and not _org_confers(row.user, space.pk, rbac.Action.MANAGE_MAKERSPACE)
                     for row in whole):
        raise StaffRoleRefused(LAST_MANAGER, gettext(
            "The limits stored for staff would apply again and limit every manager, so nobody could change the settings "
            "of the space. First make someone Space Manager for the whole space."))

"""Who may open a machine to every member or change its required test (decision 2343).

Both decide for members of every unit, so staff limited to one unit change them only on a machine their own unit added
after the limit was set: the rule of binding a machine (2311).
"""
from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied

from apps.accounts import rbac


def unit_people(actor, makerspace_id):
    """None for whole-space staff, else the limited staff of the actor's unit."""
    from apps.makerspaces.staff_limits import unit_staff_since

    return unit_staff_since(actor, makerspace_id, rbac.Action.MANAGE_MACHINES)


def people_to_show(actor, makerspace_id):
    """`unit_people` for a payload that only says what is closed: it refuses nobody, so the scope walk skips it."""
    return unit_people(actor, makerspace_id)


def of_other_units(people, machine):
    from apps.makerspaces.staff_limits import added_by_unit

    return people is not None and not added_by_unit(people, machine)


def require_member_access_authority(actor, machine):
    if of_other_units(unit_people(actor, machine.makerspace_id), machine):
        error = PermissionDenied()
        error.detail = {"code": "unit_scope_forbids", "detail": gettext(
            "Your role is limited to one unit, so you can only change this on a machine that your unit added.")}
        raise error

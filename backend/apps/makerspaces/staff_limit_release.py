"""Decision 2200: switching a limit on staff off is confirmed first, because the staff it confined then see every member.

Two pairs of switches confine staff: `membership.units` + `membership.unit_scoped_staff`, and `membership.groupings` +
`membership.grouping_scoped_staff`. A pair applies only while the `membership` module and both of its switches are on, so
any one of the three going off lifts it. The settings PATCH, the module installer, setup areas, space packs and `/control/`
all ask `require_staff_limits_confirmed` before they write. Without a confirmation the answer is a 409 that names who gains
access, so no screen can forget to ask; a change that lifts nobody's limit needs no confirmation. The API confirms with the
names the person was shown: when somebody else gains access by then, it is asked again (screens-04-r3 F3).
"""
from contextlib import contextmanager
from contextvars import ContextVar

from django.utils.translation import gettext, ngettext
from rest_framework import status
from rest_framework.exceptions import APIException

CODE = "staff_limits_confirmation_required"
PAIRS = {"units": ("membership.units", "membership.unit_scoped_staff"),
         "groupings": ("membership.groupings", "membership.grouping_scoped_staff")}
_confirmed = ContextVar("staff_limits_confirmed", default=False)


class StaffLimitsConfirmationRequired(APIException):
    """409: this change lifts a limit on staff; send it again with `confirm_staff_limits` and `staff_limits_shown` once a person has agreed."""
    status_code = status.HTTP_409_CONFLICT
    default_code = CODE

    def __init__(self, names, by_kind):
        super().__init__({"detail": message(names), "code": CODE}, CODE)
        # DRF turns constructor values into strings. These are response data.
        self.detail.update(count=len(names), staff=names, staff_limits=by_kind)


def message(names):
    return ngettext(
        "%(count)d staff member limited to part of the members will see every member: %(names)s. Confirm to continue.",
        "%(count)d staff members limited to part of the members will see every member: %(names)s. Confirm to continue.",
        len(names)) % {"count": len(names), "names": ", ".join(names)}


@contextmanager
def staff_limits_confirmed(value=True):
    """Every switch write inside the block counts as confirmed, however deep the service that makes it.

    `value` is True (whoever it is), or the names that were agreed to: `{"units": [...], "groupings": [...]}`.
    """
    token = _confirmed.set(value)
    try:
        yield
    finally:
        _confirmed.reset(token)


def _applied(modules, features):
    if "membership" not in (modules or ()):
        return set()
    return {kind for kind, keys in PAIRS.items() if set(keys) <= set(features or ())}


def _limited(space_id, kinds):
    from apps.groupings.models import StaffGroupingScope
    from apps.makerspaces.account_profile import display_name_for_user
    from apps.makerspaces.models_member_units import StaffUnitScope
    people = {}
    for kind, model in (("units", StaffUnitScope), ("groupings", StaffGroupingScope)):
        if kind in kinds:
            for row in model.objects.filter(makerspace_id=space_id, membership__status="active").select_related("membership__user"):
                people[row.membership.user_id] = display_name_for_user(row.membership.user)
    return sorted(people.values(), key=str.casefold)


def limited_staff_names(space, reader):
    """Who each kind of limit confines now, by name. A reader who is limited too learns nobody's name."""
    from apps.accounts import rbac
    from apps.groupings.scope import rules_for
    from apps.makerspaces.member_unit_scope import unit_paths_for
    applied = _applied(space.enabled_modules, space.enabled_features)
    # The action is named, so an organization grant for something else does not lift the reader's own limit here.
    action = rbac.Action.MANAGE_MAKERSPACE
    if applied and (unit_paths_for(reader, space.pk, action) is not None or rules_for(reader, space.pk, action) is not None):
        applied = set()
    return {kind: _limited(space.pk, {kind}) if kind in applied else [] for kind in PAIRS}


def staff_released(space_id, before, after):
    """Names of the staff whose limit the change lifts; `before` and `after` are `(modules, features)`."""
    lifted = _applied(*before) - _applied(*after)
    return _limited(space_id, lifted) if space_id and lifted else []


def _agreed(answer, by_kind):
    return isinstance(answer, dict) and all(sorted(answer.get(kind) or []) == sorted(names) for kind, names in by_kind.items())


def require_staff_limits_confirmed(space, modules, features, confirmed=False):
    """Refuse switches that lift a staff limit unless confirmed, and those that would limit every manager. `space` still holds the stored switches."""
    from apps.makerspaces.whole_space_managers import refuse_switch_on
    refuse_switch_on(space, _applied(modules, features) - _applied(space.enabled_modules, space.enabled_features))
    answer = _confirmed.get() if confirmed is False else confirmed
    if answer is True:
        return
    before, after = (space.enabled_modules, space.enabled_features), (modules, features)
    names = staff_released(space.pk, before, after)
    if not names:
        return
    by_kind = {kind: _limited(space.pk, {kind}) for kind in sorted(_applied(*before) - _applied(*after))}
    if not _agreed(answer, by_kind):
        raise StaffLimitsConfirmationRequired(names, by_kind)


def confirmation_refusal(exc):
    """The same refusal for a server command: who gains access and which option confirms it."""
    return "{} {}".format(exc.detail["detail"], gettext("Run the command again with --confirm-staff-limits."))

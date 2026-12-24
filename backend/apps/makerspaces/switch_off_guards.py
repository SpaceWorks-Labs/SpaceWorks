"""One place that refuses a capability switch-off that would silently lift a live safety or money hold (REVIEW-984).

* `safety.tagout` while a machine is tagged out (409 `tagout_open`);
* `machines.sessions` while sessions are live or held (409 `machine_sessions_open`);
* `membership.freeze` while any membership is paused (409 `pauses_active`).
The settings serializer lets the API exception through (a 409 body), the `/control/` form and the module installer
use the Django-validation form, so every path that can write `enabled_features` answers the same rule.
"""
from django.core.exceptions import ValidationError
from django.utils.translation import gettext


def require_switch_authority(actor, space_id):
    """Decision 2252: staff limited to one unit switch no module or feature of the space on or off.

    Call it BEFORE the write: `membership.units` and `membership.unit_scoped_staff` are switches too, and once
    one of them is off nobody counts as limited any more.
    """
    from apps.accounts import rbac
    from apps.makerspaces.member_unit_scope import require_space_wide
    require_space_wide(actor, space_id, rbac.Action.MANAGE_MAKERSPACE)


def require_switch_off_allowed(space_id, new_features):
    """Refuse a capability change that would strand a live operation."""
    from apps.machines.sessions_state import require_sessions_switch_off_allowed
    from apps.machines.tagout import TagoutSwitchOffRefused, machines_blocking_switch_off
    from apps.makerspaces.membership_freeze import PausesActive, pauses_blocking_switch_off
    machines = machines_blocking_switch_off(space_id, new_features)
    if machines:
        raise TagoutSwitchOffRefused(machines)
    require_sessions_switch_off_allowed(space_id, new_features)
    count, memberships = pauses_blocking_switch_off(space_id, new_features)
    if count:
        raise PausesActive(count, memberships)


def validate_switch_off_allowed(space_id, new_features):
    """Same rule as a Django `ValidationError` keyed on `enabled_features`."""
    from rest_framework.exceptions import APIException
    try:
        require_switch_off_allowed(space_id, new_features)
    except APIException as exc:
        raise ValidationError({"enabled_features": gettext(str(exc.detail["detail"]))}) from exc

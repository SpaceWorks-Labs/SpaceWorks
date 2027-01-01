"""Suspend / unblock and read-only on / off: the only writers of those states (#185).

Every manual control requires an active platform superadmin and is audited in the
space. Automatic read-only (a managed-hosting trial that ended, or an overdue hosting
invoice under auto-enforcement, #187A) has no human actor: it is audited with a null
actor and its ``source``, and only a lift naming the same source may undo it.
Lock order: makerspace -> control state. Reasons are never copied into audit meta.
"""

import logging

from django.utils.translation import gettext
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_makerspace
from apps.audit import services as audit
from apps.makerspaces.lifecycle_authority import require_platform_superadmin
from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import is_servable

from . import notifications
from .errors import SpaceControlConflict
from .models import SpaceControlState
from .write_policy import control_context

logger = logging.getLogger(__name__)

REASON_MIN, REASON_MAX = 10, 500
SOURCE = SpaceControlState.ReadOnlySource
PAUSED_REASON = "This space is paused by the platform operator."


def clean_reason(value):
    text = str(value or "").strip()
    if not REASON_MIN <= len(text) <= REASON_MAX:
        raise ValidationError({"reason": gettext('Give a reason of {REASON_MIN} to {REASON_MAX} characters.').format(REASON_MIN=REASON_MIN, REASON_MAX=REASON_MAX)})
    return text


def locked_space(makerspace_id, *, in_use=None):
    """`in_use`: the space will be in use after this change, or not (an organisation's default card may then move)."""
    if in_use is not None:
        from apps.makerspaces.lifecycle import lock_space_and_card_home
        return lock_space_and_card_home(makerspace_id, in_use=in_use)
    return lock_makerspace(makerspace_id, role="lock_only")


def locked_state(space):
    state, _ = SpaceControlState.objects.get_or_create(makerspace=space)
    return SpaceControlState.objects.select_for_update().get(pk=state.pk)


def suspend(actor, makerspace_id, reason):
    require_platform_superadmin(actor)
    reason = clean_reason(reason)
    with transaction.atomic(), control_context():
        space = locked_space(makerspace_id, in_use=False)
        # Explicit state: the superadmin's admission makes a paused space "servable" to them.
        if space.lifecycle_state != Makerspace.LifecycleState.ACTIVE or not is_servable(space):
            raise SpaceControlConflict("space_not_active", gettext("Only an active space can be paused."))
        state = locked_state(space)
        space.lifecycle_state = Makerspace.LifecycleState.SUSPENDED
        space.save(update_fields=["lifecycle_state", "updated_at"])
        state.suspended_at, state.suspension_reason, state.suspended_by = timezone.now(), reason, actor
        state.save(update_fields=["suspended_at", "suspension_reason", "suspended_by", "updated_at"])
        audit.record(actor, "space_control.suspended", makerspace=space, target=space,
                     meta={"read_only": state.read_only_at is not None})
        _move_shared_design(actor, space)
        notifications.notify(space, "suspended")
    return space


def unsuspend(actor, makerspace_id):
    require_platform_superadmin(actor)
    with transaction.atomic(), control_context():
        space = locked_space(makerspace_id, in_use=True)
        if space.lifecycle_state != Makerspace.LifecycleState.SUSPENDED:
            raise SpaceControlConflict("space_not_suspended", gettext("This space is not paused."))
        state = locked_state(space)
        _clear_suspension(space, state)
        audit.record(actor, "space_control.unsuspended", makerspace=space, target=space,
                     meta={"read_only": state.read_only_at is not None})
        _move_shared_design(actor, space)
        notifications.notify(space, "unsuspended")
        from .held_mail import release_held_mail
        release_held_mail(space.pk)
    return space


def _move_shared_design(actor, space):
    """An organisation's default card follows its spaces in use (decision 2310). The pause is a safety
    control: when the move fails (storage, an export of the next space) it stands, and the next link change,
    creation or space change moves the design."""
    from apps.card_designs.org_default_home import follow_space_use
    try:
        with transaction.atomic():
            follow_space_use(actor, space.pk)
    except Exception:  # a savepoint: whatever failed is rolled back, the pause is not
        logger.exception("The shared card design did not move for makerspace %s", space.pk)
        audit.record(actor, "card_design.org_default_move_failed", makerspace=space, target=space, meta={})


def _clear_suspension(space, state):
    space.lifecycle_state = Makerspace.LifecycleState.ACTIVE
    space.save(update_fields=["lifecycle_state", "updated_at"])
    state.suspended_at, state.suspension_reason, state.suspended_by = None, "", None
    state.save(update_fields=["suspended_at", "suspension_reason", "suspended_by", "updated_at"])


clear_suspension = _clear_suspension


def set_read_only(actor, makerspace_id, reason, *, source=SOURCE.MANUAL):
    """Turn read-only on. Returns the space, or None when an automatic source finds it
    already read-only (automatic enforcement is idempotent; a manual repeat is a 409)."""
    if source == SOURCE.MANUAL:
        require_platform_superadmin(actor)
        reason = clean_reason(reason)
    with transaction.atomic(), control_context():
        space = locked_space(makerspace_id)
        if not (is_servable(space) or space.lifecycle_state == Makerspace.LifecycleState.SUSPENDED):
            raise SpaceControlConflict("space_not_active", gettext("Only an active or paused space can be made read-only."))
        state = locked_state(space)
        if state.read_only_at is not None:
            if source != SOURCE.MANUAL:
                return None
            raise SpaceControlConflict("space_already_read_only", gettext("This space is already read-only."))
        state.read_only_at, state.read_only_reason = timezone.now(), reason
        state.read_only_source, state.read_only_by = source, actor
        state.save(update_fields=["read_only_at", "read_only_reason", "read_only_source", "read_only_by",
                                  "updated_at"])
        audit.record(actor, "space_control.read_only_enabled", makerspace=space, target=space,
                     meta={"source": source})
        notifications.notify(space, "read_only")
    return space


def lift_read_only(actor, makerspace_id, *, source=None):
    """Turn read-only off. A manual lift (``source=None``) needs the superadmin and lifts
    any source; an automatic lift only undoes its own source and is a no-op otherwise."""
    if source is None:
        require_platform_superadmin(actor)
    with transaction.atomic(), control_context():
        space = locked_space(makerspace_id)
        state = locked_state(space)
        if state.read_only_at is None or (source is not None and state.read_only_source != source):
            if source is not None:
                return None
            raise SpaceControlConflict("space_not_read_only", gettext("This space is not read-only."))
        previous = state.read_only_source
        state.read_only_at, state.read_only_reason, state.read_only_source, state.read_only_by = None, "", "", None
        state.save(update_fields=["read_only_at", "read_only_reason", "read_only_source", "read_only_by",
                                  "updated_at"])
        audit.record(actor, "space_control.read_only_lifted", makerspace=space, target=space,
                     meta={"source": previous})
        notifications.notify(space, "read_only_lifted")
    return space

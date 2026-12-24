"""Decision 975 (6): the staff Hold state, and the request-first form deadline sweeps.

    requested | awaiting_vouches | accepted_awaiting_form --hold--> held --unhold--> (the state it was held from)

* Staff (`manage_members`, inside their unit/grouping scope) park a pending application with a note the applicant
  reads and an optional expiry (`hold_until`, at most 365 days). Behind `membership.hold_requests`; switching it off
  never strands a held request -- `unhold`, decline and cancel stay available.
* A held request does not expire (it is excluded from the admission expiry sweep). When `hold_until` passes the sweep
  puts it back as `via: expiry`; any unhold restarts the expiry clock (or the form deadline) so the applicant is not
  punished for the pause.
* `send_form_reminders` nudges applicants whose request-first form is due within two days, once.

Lock order: makerspace, then request.
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.lock_order import lock_makerspace
from apps.accounts import rbac
from apps.audit import services as audit
from apps.makerspaces.member_unit_scope import require_request_in_scope
from apps.makerspaces.membership_admission_settings import AdmissionError, settings_for
from apps.makerspaces.membership_features import require_membership_feature_locked
from apps.makerspaces.models import MembershipRequest

logger = logging.getLogger(__name__)
HOLDABLE_STATES = ("requested", "awaiting_vouches", "accepted_awaiting_form")
MAX_HOLD_DAYS = 365
REMINDER_WINDOW = timedelta(days=2)


def _locked(request_id, makerspace_id):
    space = lock_makerspace(makerspace_id, role="write")
    row = MembershipRequest.objects.select_for_update(of=("self",)).select_related("selected_plan", "user").get(
        pk=request_id, makerspace=space)
    return space, row


def hold_request(actor, request, note, until=None):
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    note = (note or "").strip()
    if not note or len(note) > 1000:
        raise ValidationError({"note": gettext("Say why this application is on hold (up to 1000 characters).")})
    now = timezone.now()
    if until is not None and not now < until <= now + timedelta(days=MAX_HOLD_DAYS):
        raise ValidationError({"until": gettext("Choose a time within the next year.")})
    with transaction.atomic():
        assert_write_allowed(request.makerspace_id)
        space, row = _locked(request.pk, request.makerspace_id)
        if not rbac.can(actor, rbac.Action.MANAGE_MEMBERS, space.pk):
            raise PermissionDenied()
        require_request_in_scope(actor, row, rbac.Action.MANAGE_MEMBERS)
        require_membership_feature_locked(space.pk, "hold_requests")
        if (row.assigned_role_id and row.assigned_role.granted_actions) or not row.admission_managed \
                or row.user_id is None or row.state not in HOLDABLE_STATES or row.approved_at:
            raise AdmissionError("membership_hold_not_allowed", gettext("Only a pending application can be put on hold."))
        previous = row.state
        row.held_from_state, row.state = previous, MembershipRequest.State.HELD
        row.hold_note, row.hold_until, row.held_at = note, until, now
        row.save(update_fields=["held_from_state", "state", "hold_note", "hold_until", "held_at", "updated_at"])
        audit.record(actor, "membership.request_held", makerspace=space, target=row,
                     meta={"from_state": previous, "to_state": row.state,
                           "until": until.isoformat() if until else None})
        from apps.makerspaces.membership_admission_notifications import notify_admission
        notify_admission(row, "held")
    return row


def _release(actor, space, row, via):
    """Put a held request back where it was; the caller holds the locks."""
    now = timezone.now()
    policy = settings_for(space)
    previous, restored = row.state, row.held_from_state or MembershipRequest.State.REQUESTED
    row.state = restored
    if restored == MembershipRequest.State.ACCEPTED_AWAITING_FORM:
        row.form_due_at = row.expires_at = now + timedelta(days=policy.form_due_days)
        row.form_reminded_at = None
    else:
        row.expires_at = now + timedelta(days=policy.request_expiry_days)
    row.hold_note, row.hold_until, row.held_at, row.held_from_state = "", None, None, ""
    row.save(update_fields=["state", "form_due_at", "expires_at", "form_reminded_at", "hold_note", "hold_until",
                            "held_at", "held_from_state", "updated_at"])
    audit.record(actor, "membership.request_unheld", makerspace=space, target=row,
                 meta={"from_state": previous, "to_state": restored, "via": via})
    return row


def unhold_request(actor, request):
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    with transaction.atomic():
        assert_write_allowed(request.makerspace_id)
        space, row = _locked(request.pk, request.makerspace_id)
        if not rbac.can(actor, rbac.Action.MANAGE_MEMBERS, space.pk):
            raise PermissionDenied()
        require_request_in_scope(actor, row, rbac.Action.MANAGE_MEMBERS)
        if row.state != MembershipRequest.State.HELD:
            raise AdmissionError("membership_not_held", gettext("This application is not on hold."))
        return _release(actor, space, row, "staff")


def sweep_join_order(*, now=None, limit=200, counts=None):
    """Release holds whose expiry passed and send the one form-due reminder. Called by `sweep_admissions`."""
    from apps.makerspaces.platform import module_enabled
    from apps.makerspaces.scheduled_scope import live_space_ids
    from apps.operations.cloud_jobs import bounded, rotation
    from apps.tenant_migration.gate_runtime import fanout_tenant_write
    now = now or timezone.now()
    counts = counts if counts is not None else {}
    scoped = rbac.scope_for_scheduled_work(MembershipRequest.objects.all()).filter(
        admission_managed=True, makerspace_id__in=live_space_ids("membership"))
    # Both passes take turns: a request that keeps failing stays due and must not hold back the others.
    due_holds = rotation.turn(scoped.filter(state="held", hold_until__lte=now), "membership-admissions:unhold", limit)
    failure_count = "skipped" if bounded.active() else "failed"
    for row in bounded.page(due_holds, "membership-admissions:unhold"):
        with fanout_tenant_write(row.makerspace_id, operation="membership_admission_unhold", counts=counts) as allowed:
            if not allowed:
                continue
            try:
                with transaction.atomic():
                    space, locked = _locked(row.pk, row.makerspace_id)
                    if module_enabled(space, "membership") and locked.state == "held" and locked.hold_until \
                            and locked.hold_until <= now:
                        _release(None, space, locked, "expiry")
                        counts["unheld"] = counts.get("unheld", 0) + 1
            except Exception:  # noqa: BLE001 -- one request never stops the sweep
                counts[failure_count] = counts.get(failure_count, 0) + 1
                logger.warning("membership_admission_unhold_failed", extra={"request_id": row.pk})
    soon = rotation.turn(scoped.filter(
        state="accepted_awaiting_form", form_reminded_at__isnull=True, form_due_at__gt=now,
        form_due_at__lte=now + REMINDER_WINDOW), "membership-admissions:form-reminder", limit)
    for row in bounded.page(soon, "membership-admissions:form-reminder"):
        with fanout_tenant_write(row.makerspace_id, operation="membership_form_reminder", counts=counts) as allowed:
            if not allowed:
                continue
            try:
                with transaction.atomic():
                    space, locked = _locked(row.pk, row.makerspace_id)
                    if not module_enabled(space, "membership") or locked.state != "accepted_awaiting_form" \
                            or locked.form_reminded_at or locked.form_due_at is None \
                            or not now < locked.form_due_at <= now + REMINDER_WINDOW:
                        continue
                    locked.form_reminded_at = now
                    locked.save(update_fields=["form_reminded_at", "updated_at"])
                    audit.record(None, "membership.form_reminder_sent", makerspace=space, target=locked,
                                 meta={"form_due_at": locked.form_due_at.isoformat()})
                    from apps.makerspaces.membership_admission_notifications import notify_admission
                    notify_admission(locked, "form_reminder")
                    counts["reminded"] = counts.get("reminded", 0) + 1
            except Exception:  # noqa: BLE001
                counts[failure_count] = counts.get(failure_count, 0) + 1
                logger.warning("membership_form_reminder_failed", extra={"request_id": row.pk})
    return counts

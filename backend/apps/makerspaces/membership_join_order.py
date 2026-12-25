"""Decision 975 (1, 2, 3, 4): the join order -- WHEN the form is asked -- and the automatic decisions around it.

    form_first     (shipped)  the applicant sends profile + form together; staff decide.
    request_first             the applicant sends a profile-only request; staff accept it
                              (`requested` -> `accepted_awaiting_form`, `form_due_at` set); the applicant completes the form
                              through `member/makerspaces/<id>/admission/form`; the request returns to the staff queue
                              with `form_completed_at` set and staff approve it as usual.
    direct                    the form is submitted with the request and, when it is complete (and any configured
                              condition holds), the request is approved at once and runs the SAME `advance` chain
                              (`charge_admission` -> payment gate -> `activate_admission`) -- no separate pipeline.

`join_mode` (who may join / who decides) is independent: `closed`, `invite_only` and vouching keep their gates. Every
order is inert while `membership.join_order` is off (form-first). Lock order is the rest of admission's:
makerspace, then request.
"""
import json
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied

from apps.core.lock_order import lock_makerspace
from apps.audit import services as audit
from apps.makerspaces import join_contract, membership_auto_approval
from apps.makerspaces.join_contract import JoinOrder
from apps.makerspaces.membership_admission_settings import AdmissionError, settings_for, vouching_on
from apps.makerspaces.membership_features import membership_feature_on
from apps.makerspaces.models import MembershipRequest

ACCEPTED = MembershipRequest.State.ACCEPTED_AWAITING_FORM
STAGE_ACCEPT, STAGE_APPROVE = "accept", "approve"
#: Conditions that cannot hold before the applicant has submitted the form / been charged.
_NOT_YET_AT_ACCEPT = ("form_complete", "payment_received")


def effective_order(makerspace, policy):
    """The order in force: the plan override (already merged into `policy` by `plan_policy`), form-first when the
    switch is off or admission is not configured."""
    if not getattr(policy, "configured", False) or not membership_feature_on(makerspace, "join_order"):
        return JoinOrder.FORM_FIRST
    return policy.join_order or JoinOrder.FORM_FIRST


def has_questions(schema):
    if isinstance(schema, dict):
        return bool(schema.get("questions"))
    return bool(schema)


def in_profile_stage(row):
    """A request-first request that has not had its form yet (it holds profile data only)."""
    return row.form_completed_at is None and has_questions(row.application_schema)


def link_for(makerspace, invite_code):
    """The invite link behind `invite_code` (live or spent -- the caller already redeemed it), or None."""
    from apps.makerspaces.membership_invite_links import code_digest
    from apps.makerspaces.models import MembershipInviteLink
    if not invite_code:
        return None
    return MembershipInviteLink.objects.filter(makerspace=makerspace, code_digest=code_digest(invite_code)).first()


def apply_link_groupings(makerspace, chosen, link):
    """Merge the grouping values an invite link presets into the applicant's chosen ones (the invitation wins).
    Inert (`chosen is None`) while `membership.groupings` is off; a preset whose value was archived is skipped."""
    if chosen is None or link is None or not link.grouping_values:
        return chosen
    from apps.groupings.assign import _live_value
    from apps.groupings.services import GroupingError
    merged = dict(chosen)
    for dimension_id, value_id in link.grouping_values.items():
        try:
            merged[int(dimension_id)] = _live_value(makerspace, int(dimension_id), int(value_id))
        except (GroupingError, TypeError, ValueError):
            continue
    return merged


def mark_form_complete(row, now=None):
    row.form_completed_at = now or timezone.now()


# -- request-first: accept, then the member's form --------------------------------------------------------------------

def accept_for_form(actor, row, policy, role=None, *, auto=False, passed=()):
    """Accept a profile-only request: it now owes the form by `form_due_at`. The caller holds the locks."""
    now = timezone.now()
    previous = row.state
    if role is not None:
        row.assigned_role = role
    due = now + timedelta(days=policy.form_due_days)
    row.state, row.form_due_at, row.expires_at, row.form_reminded_at = ACCEPTED, due, due, None
    row.decided_at = now
    row.save(update_fields=["assigned_role", "state", "form_due_at", "expires_at", "form_reminded_at", "decided_at",
                            "updated_at"])
    audit.record(actor, "membership.request_accepted", makerspace=row.makerspace, target=row,
                 meta={"from_state": previous, "to_state": row.state, "form_due_at": due.isoformat(), "auto": auto,
                       "passed": list(passed)})
    from apps.makerspaces.membership_admission_notifications import notify_admission
    notify_admission(row, "accepted_awaiting_form")
    join_contract.on_request_accepted(row)
    return row


def form_payload(row):
    """What the member form screen needs: the schema (staff-only questions removed), saved answers and the deadline."""
    from apps.makerspaces.membership_admission_forms import answers_for
    from apps.makerspaces.membership_plan_policy import public_schema
    return {
        "request_id": row.pk, "state": row.state, "schema": public_schema(row.application_schema),
        "answers": answers_for(row), "form_due_at": row.form_due_at, "form_completed_at": row.form_completed_at,
        "editable": row.state == ACCEPTED,
    }


def complete_form(user, row, raw_answers):
    """The applicant's form (request-first). Validates against the schema snapshot taken at request time, stores the
    answers (the profile extras already on the request are kept) and puts the request back in the staff queue, or
    straight through when an automatic decision applies."""
    from apps.makerspaces import membership_answer_audit, membership_join_fields
    from apps.makerspaces.guards import require_module
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    with transaction.atomic():
        assert_write_allowed(row.makerspace_id)
        space = lock_makerspace(row.makerspace_id, role="write")
        row = MembershipRequest.objects.select_for_update(of=("self",)).select_related("selected_plan", "user").get(
            pk=row.pk, makerspace=space)
        if row.user_id != user.pk:
            raise PermissionDenied()
        require_module(space, "membership")
        if row.state != ACCEPTED:
            raise AdmissionError("membership_form_not_due", gettext("This application is not waiting for your form."))
        if row.form_due_at and row.form_due_at <= timezone.now():
            raise AdmissionError("membership_form_overdue", gettext("The time to complete this form has passed."))
        from apps.makerspaces.membership_plan_policy import plan_policy
        policy = plan_policy(space, row.selected_plan, settings_for(space))
        previous = row.application_answers
        row.application_answers = membership_join_fields.encode(
            row.application_schema, raw_answers, membership_join_fields.stored(row) or None, request=row)  # decision 989
        mark_form_complete(row)
        row.state = MembershipRequest.State.REQUESTED
        if vouching_on(space, policy):
            from apps.makerspaces.membership_vouching import valid_vouches
            if valid_vouches(row, policy).count() < policy.vouches_required:  # vouches given before acceptance count
                row.state = MembershipRequest.State.AWAITING_VOUCHES
        row.expires_at = timezone.now() + timedelta(days=policy.request_expiry_days)
        row.save(update_fields=["application_answers", "form_completed_at", "state", "expires_at", "updated_at"])
        membership_answer_audit.record_change(user, row, previous, row.application_answers, via="form")
        audit.record(user, "membership.form_completed", makerspace=space, target=row,
                     meta={"from_state": ACCEPTED, "to_state": row.state})
        from apps.makerspaces.membership_admission_notifications import notify_admission
        notify_admission(row, "form_completed")
        join_contract.on_form_completed(row)
        decided = decide_after_form(row, policy)
        return decided if decided is not None else row


# -- automatic decisions ----------------------------------------------------------------------------------------------

def _conditions_for(row, policy, order, stage):
    """The condition list this decision checks, and whether any automatic decision applies at all."""
    configured = None
    if membership_auto_approval.enabled(row.makerspace, policy):
        raw = policy.auto_approval_conditions
        configured = raw if isinstance(raw, list) else [None]
    if order == JoinOrder.DIRECT:
        # Direct: the form must be complete; payment is gated by `advance` itself, never by a pre-check.
        base = [{"type": "form_complete"}]
        extra = [c for c in (configured or []) if not isinstance(c, dict) or c.get("type") not in _NOT_YET_AT_ACCEPT]
        conditions = base + extra
    elif configured is not None:
        conditions = configured
    else:
        return None
    if stage == STAGE_ACCEPT:
        conditions = [c for c in conditions if not isinstance(c, dict) or c.get("type") not in _NOT_YET_AT_ACCEPT]
    return conditions


def decide_automatically(row, policy, stage):
    """Run the automatic decision for `stage` and return the activated membership / the moved request, or None when
    the request stays for staff. Every evaluation with conditions is audited with what passed and failed."""
    order = effective_order(row.makerspace, policy)
    conditions = _conditions_for(row, policy, order, stage)
    if conditions is None:
        return None
    ok, passed, failed = membership_auto_approval.evaluate(row, policy, conditions)
    if stage == STAGE_APPROVE and ok and vouching_on(row.makerspace, policy):
        from apps.makerspaces.membership_vouching import valid_vouches
        if valid_vouches(row, policy).count() < policy.vouches_required:
            ok, failed = False, failed + ["vouches"]
    audit.record(None, "membership.auto_approval_checked", makerspace=row.makerspace, target=row,
                 meta={"stage": stage, "order": str(order), "result": "passed" if ok else "failed",
                       "passed": passed, "failed": failed,
                       **({"reasons": {"age_range": "self_declared_dob"}} if "age_range" in failed else {})})
    if not ok:
        return None
    if stage == STAGE_ACCEPT:
        return accept_for_form(None, row, policy, auto=True, passed=passed)
    return approve_automatically(row, policy, passed)


def approve_automatically(row, policy, passed):
    from apps.makerspaces.membership_admission import advance
    from apps.makerspaces.membership_admission_settings import AdmissionError, ensure_join_allowed
    if row.user.access_status != "active":
        return None  # restricted: staff decide, and nothing is charged
    try:
        ensure_join_allowed(row.makerspace, plan=row.selected_plan)
    except AdmissionError:
        return None  # closed since they applied: staff decide, and nothing is charged
    row.approved_at = timezone.now()
    row.approved_by = None
    row.save(update_fields=["approved_at", "approved_by", "updated_at"])
    audit.record(None, "membership.application_auto_approved", makerspace=row.makerspace, target=row,
                 meta={"passed": passed, "order": str(effective_order(row.makerspace, policy))})
    # The charge and the membership need a named creator (`Payment.created_by` is required), exactly as open mode
    # joins run `advance` as the applicant; `approved_by` stays empty so the audit shows no staff decision.
    return advance(row.user, row, policy)


def decide_after_form(row, policy):
    """The decision once the request-first form is in: vouches that replace approval, else the configured
    conditions, else open mode approves."""
    from apps.makerspaces.membership_helpers import staff_revoked

    if staff_revoked(row.makerspace, row.user_id):
        return None
    if (row.state == "requested" and policy.vouch_replaces_approval and vouching_on(row.makerspace, policy)):
        from apps.makerspaces.membership_vouching import valid_vouches
        if valid_vouches(row, policy).count() >= policy.vouches_required:
            return approve_automatically(row, policy, ["vouches"])
    if _conditions_for(row, policy, effective_order(row.makerspace, policy), STAGE_APPROVE) is None:
        return approve_automatically(row, policy, ["open"]) if policy.join_mode == "open" else None
    return decide_automatically(row, policy, STAGE_APPROVE)


def after_submit(row, policy, order):
    """Called by the request/claim entry points once the row is created (and not parked for vouches).
    Returns `(handled, result)`: `handled` False means no order or condition applies and the caller keeps its
    shipped behaviour (open mode approves, anything else waits for staff); True means this module decided -- the
    result is the membership / request to hand back, or None when the request stays with staff."""
    if order == JoinOrder.REQUEST_FIRST and in_profile_stage(row):
        if policy.join_mode == "open":
            return True, accept_for_form(None, row, policy, auto=True, passed=["open"])
        if _conditions_for(row, policy, order, STAGE_ACCEPT) is None:
            return False, None
        return True, decide_automatically(row, policy, STAGE_ACCEPT)
    if _conditions_for(row, policy, order, STAGE_APPROVE) is None:
        return False, None
    return True, decide_automatically(row, policy, STAGE_APPROVE)


def validate_order_write(makerspace, values, row):
    """Refuse CHANGING the order (or turning auto-approval on) while its switch is off. Re-sending the stored
    value (the editor posts every field back) is not a change, so saved data never blocks a save."""
    from rest_framework.exceptions import PermissionDenied as Denied
    order = values.get("join_order")
    if order and order != row.join_order and not membership_feature_on(makerspace, "join_order"):
        raise Denied({"code": "feature_disabled", "feature": "membership.join_order",
                      "detail": gettext("Turn on membership.join_order to change the join order.")})
    if values.get("auto_approve") and not row.auto_approve and not membership_feature_on(makerspace, "auto_approval"):
        raise Denied({"code": "feature_disabled", "feature": "membership.auto_approval",
                      "detail": gettext("Turn on membership.auto_approval to approve applications automatically.")})
    return values


def snapshot_json(row):
    try:
        return json.loads(row.application_answers) if row.application_answers else {}
    except (ValueError, TypeError):
        return {}

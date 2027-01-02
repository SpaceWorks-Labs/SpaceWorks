"""Round 19 shard 06 (decisions 627, 898-elapsed, 760): membership hold and join order - request expiry / form due / hold windows are ELAPSED durations.

The product adds ``timedelta(days=N)`` to the clock for a request expiry, a form deadline and a hold limit (decision 898 family: abuse / courtesy windows, not tenant calendar days;
the existing admission code does the same), so the proof pins the exact elapsed arithmetic and the microsecond comparison, in a space whose local day differs from UTC:

* ``membership_join_hold.hold_request``    ``until`` must satisfy ``now < until <= now + 365 d`` (STRICT lower, INCLUSIVE upper); ``held_at`` is the clock
* ``membership_join_hold._release``        the restored request expires ``now + request_expiry_days`` (or ``now + form_due_days`` for an accepted-awaiting-form one)
* ``membership_join_hold.sweep_join_order``  a hold is released from ``hold_until <= now`` (INCLUSIVE); the form reminder covers ``now < form_due_at <= now + 2 d``
* ``membership_join_order.accept_for_form``  the form is due ``now + form_due_days``
* ``membership_join_order.complete_form``    refused once ``form_due_at <= now`` (STRICT: still open one microsecond before); the request then expires ``now + request_expiry_days``
* ``membership_join_order.mark_form_complete``  records the clock (or the given instant) and nothing else
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest import mock

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r19_world_census_D04 import DAY, EDGE, mk_world, stored
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import key

_H, _O = "makerspaces.membership_join_hold", "makerspaces.membership_join_order"
POLICY = NS(request_expiry_days=30, form_due_days=7, configured=True)


def _request(tenant, **values):
    from apps.makerspaces.models import MembershipRequest
    MembershipRequest.objects.filter(makerspace=tenant.space, user=tenant.member).delete()
    base = dict(makerspace=tenant.space, user=tenant.member, kind="request", state="requested", requested_by=tenant.member, admission_managed=True)
    return MembershipRequest.objects.create(**{**base, **values})


def _quiet(patch, *modules):
    """Notification delivery and the module / feature switches are not the subject here."""
    from apps.makerspaces import membership_admission_notifications as notifications
    patch.setattr(notifications, "notify_admission", lambda row, event: None)
    for module in modules:
        patch.setattr(module, "settings_for", lambda space: POLICY, raising=False)


def _hold_gates(patch):
    from apps.makerspaces import membership_join_hold as hold
    _quiet(patch, hold)
    patch.setattr(hold, "require_membership_feature_locked", lambda space_id, feature: None)
    patch.setattr(hold, "require_request_in_scope", lambda actor, row, action: None)


def hold_request(invoke, case, patch):
    from rest_framework.exceptions import ValidationError
    w = mk_world(case)
    tenant = NS(space=w.space, member=w.member)
    _hold_gates(patch)
    freeze(patch, case.now)
    for until, ok in ((case.now, False), (case.now + EDGE, True), (case.now + 365 * DAY, True), (case.now + 365 * DAY + EDGE, False), (None, True)):
        row = _request(tenant)
        try:
            held = invoke(w.actor, row, "away", until)
        except ValidationError:
            assert not ok, (case.name, until)
            continue
        assert ok and held.state == "held" and held.held_at == case.now and held.hold_until == until, (case.name, until)


def release(invoke, case, patch):
    from apps.makerspaces import membership_join_hold as hold
    w = mk_world(case)
    tenant = NS(space=w.space, member=w.member)
    _quiet(patch, hold)
    freeze(patch, case.now)
    plain = invoke(w.actor, w.space, _request(tenant, state="held", held_from_state="requested", hold_note="n", hold_until=case.now), "staff")
    assert plain.state == "requested" and plain.expires_at == case.now + 30 * DAY and plain.hold_until is None, case.name  # elapsed 30 days, not 30 local days
    form = invoke(w.actor, w.space, _request(tenant, state="held", held_from_state="accepted_awaiting_form", hold_note="n"), "expiry")
    assert form.state == "accepted_awaiting_form" and form.form_due_at == form.expires_at == case.now + 7 * DAY, case.name
    assert form.form_reminded_at is None, case.name


def _held(tenant, value):
    return _request(tenant, state="held", held_from_state="requested", hold_note="n", hold_until=value)


def _awaiting(tenant, value):
    return _request(tenant, state="accepted_awaiting_form", form_due_at=value)


def _sweep_gates(patch):
    from apps.makerspaces import membership_join_hold as hold
    _quiet(patch, hold)


def _sweep(invoke, tenant, at, row):
    from apps.makerspaces.models import MembershipRequest
    with mock.patch("apps.makerspaces.scheduled_scope.live_space_ids", lambda feature, *_rest: {tenant.space.pk}):
        invoke(now=at)
    after = MembershipRequest.objects.get(pk=row.pk)
    return after.state != "held" if row.state == "held" else after.form_reminded_at is not None


def accept_for_form(invoke, case, patch):
    from apps.makerspaces import membership_join_order as order
    w = mk_world(case)
    _quiet(patch)
    patch.setattr(order.join_contract, "on_request_accepted", lambda row: None)
    freeze(patch, case.now)
    row = invoke(w.actor, _request(NS(space=w.space, member=w.member)), POLICY)
    assert row.state == "accepted_awaiting_form" and row.decided_at == case.now, case.name
    assert row.form_due_at == row.expires_at == case.now + 7 * DAY and row.form_reminded_at is None, (case.name, row.form_due_at)  # elapsed 7 days


def _complete_gates(patch):
    from apps.makerspaces import membership_answer_audit, membership_join_fields, membership_plan_policy
    from apps.makerspaces import membership_join_order as order
    _quiet(patch, order)
    patch.setattr(order.join_contract, "on_form_completed", lambda row: None)
    patch.setattr(order, "decide_after_form", lambda row, policy: None, raising=False)
    patch.setattr(order, "vouching_on", lambda space, policy: False)
    patch.setattr(membership_plan_policy, "plan_policy", lambda space, plan, settings: POLICY)
    patch.setattr(membership_join_fields, "encode", lambda schema, raw, stored, request=None, **_more: "{}")
    patch.setattr(membership_join_fields, "stored", lambda row: None)
    patch.setattr(membership_answer_audit, "record_change", lambda *args, **values: None)


def _complete(invoke, tenant, at, row):
    from apps.makerspaces.membership_admission_settings import AdmissionError
    from apps.makerspaces.models import MembershipRequest
    try:
        invoke(tenant.member, row, {})
    except AdmissionError:
        return False
    after = MembershipRequest.objects.get(pk=row.pk)
    assert after.form_completed_at == at and after.expires_at == at + 30 * DAY and after.state == "requested", (at, after.expires_at)
    return True


def mark_complete(invoke, case, patch):
    freeze(patch, case.now)
    row = NS(form_completed_at=None)
    invoke(row)
    assert row.form_completed_at == case.now, case.name
    invoke(row, case.bounds[1])
    assert row.form_completed_at == case.bounds[1], case.name


def _case(module, name, exercise):
    operation = key(module, name)
    return operation, callable_case(operation, exercise)


_SWEEP, _COMPLETE = key(_H, "sweep_join_order"), key(_O, "complete_form")
CASES = dict((_case(_H, "hold_request", hold_request), _case(_H, "_release", release), _case(_O, "accept_for_form", accept_for_form),
              _case(_O, "mark_form_complete", mark_complete)))
CASES[_SWEEP] = stored(_SWEEP, ((_held, "due_lte", timedelta()), (_awaiting, "live_gt", timedelta()), (_awaiting, "due_lte", -2 * DAY)), _sweep,
                       scoped=False, flag=True, per_probe=True, prepare=_sweep_gates)
CASES[_COMPLETE] = stored(_COMPLETE, ((_awaiting, "live_gt", timedelta()),), _complete, scoped=False, flag=True, per_probe=True, prepare=_complete_gates)
DATABASE_CASES = set(CASES) - {key(_O, "mark_form_complete")}

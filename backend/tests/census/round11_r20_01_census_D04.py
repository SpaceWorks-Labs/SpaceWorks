"""Round 20 shard 01 (decisions 558(b), 627, 760, 898): rows whose body reads NO clock, each with a premise re-checked from the CURRENT source on every run.

The premise (``round11_r20_world.clock_free``) is part of the proof: no clock/date call, no date-arithmetic attribute, no clock-named name is read by the function itself, so there is no
calendar boundary to probe in it (any time work is done by a callee, which is its own inventory row). What each row does instead:

* value / config gates  ``financial_year.start_month`` (month number), ``SpaceControlState.has_schedule`` (stored instants only tested for presence), ``MembershipPlan.effective_grace_days`` (day COUNT sum),
  ``HostingPlanAssignmentSerializer.get_trial_expired`` (stored stamp presence), ``reminder_policy.validate_reminder_lead_hours`` (hour COUNTS 1..8760), the evidence retention setting checks,
  ``managed_hosting.enforcement.monthly_refusal`` (usage + adding > limit, the month window lives in ``monthly_used``), the membership dues readers
* stored-instant equality re-checks  the loan notification ``eligible`` / ``eligible_renewal`` / ``_row`` compare a STORED instant (``return_due_at``, ``created_at``)
  with the value the envelope / schedule carried - never with ``now`` (the clock lives in the discover/dispatch rows)
* the event-payout reminder ``resolve`` does read ``now`` since decision 2398: it has its own boundary case below
* ``due_deliveries`` accepts ``now`` and ignores it (executed below: the filter text has no time term), ``meter_due`` compares usage METERS, ``Payment.save`` pins the stored ``due_at``
"""
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest

from tests.census.scenarios_census_D04 import EDGE, key
from tests.census.round11_r20_world_census_D04 import premise_entry, probes, resolve


def start_month(case, patch):
    from apps.makerspaces import financial_year
    fn = financial_year.start_month
    assert fn(NS(financial_year_start_month=4)) == 4 and fn(NS(financial_year_start_month=12)) == 12
    for bad in (None, 0, 13, -1):
        assert fn(NS(financial_year_start_month=bad)) == financial_year.DEFAULT_FINANCIAL_YEAR_START_MONTH, (case.name, bad)


def has_schedule(case, patch):
    getter = resolve("space_controls.models", "SpaceControlState.has_schedule")
    _, _, clocks = probes(case)
    assert getter(NS(archive_on=None, purge_due_at=None)) is False
    for at in clocks:  # a stored instant makes the control scheduled whatever the day
        assert getter(NS(archive_on=at, purge_due_at=None)) is True and getter(NS(archive_on=None, purge_due_at=at)) is True, (case.name, at)


def trial_expired(case, patch):
    getter = resolve("managed_hosting.serializers", "HostingPlanAssignmentSerializer.get_trial_expired")
    _, _, clocks = probes(case)
    assert getter(None, NS(trial_expired_at=None)) is False
    assert all(getter(None, NS(trial_expired_at=at)) is True for at in clocks), case.name


def grace_days(case, patch):
    getter = resolve("makerspaces.models_membership_plans", "MembershipPlan.effective_grace_days")
    assert getter(NS(renewal_grace_days=3, renewal_extra_grace_days=2)) == 5
    assert getter(NS(renewal_grace_days=None, renewal_extra_grace_days=None)) == 0


def lead_hours(case, patch):
    from django.core.exceptions import ValidationError as DjangoError
    from rest_framework.exceptions import ValidationError as DrfError
    fn = resolve("makerspaces.reminder_policy", "validate_reminder_lead_hours")
    assert fn([]) == [] and fn([1, 24, 8760]) == [1, 24, 8760]
    for bad in ([0], [8761], [24, 24], [True], [1.5], "24", [1] * 101, [-3]):
        with pytest.raises((DjangoError, DrfError)):
            fn(bad)


def due_deliveries(case, patch):
    from apps.notifications.envelope_push_leases import due_deliveries as fn
    from apps.notifications.models_push import MemberPushDelivery
    _, _, clocks = probes(case)
    texts = {str(fn(MemberPushDelivery.objects.all(), at).query) for at in clocks + (None,)}
    assert len(texts) == 1, "due_deliveries must give the same query whatever `now` is"


def payout_reminder_step(case, patch):
    """Decision 2398: a step is sent until the next one is due, and from that instant only the newest one."""
    from apps.integrations import notification_money_timing
    from apps.payments.event_payouts import reminders as module
    first, later = 86400, 7 * 86400
    patch.setattr(notification_money_timing, "offsets", lambda space, event: (first, later))
    patch.setattr(module, "needs_details", lambda row: True)
    patch.setattr(module, "identity", lambda row: "obligation:12345678-1234-5678-1234-567812345678:version:1")
    for now in (case.now - EDGE, case.now, case.now + EDGE):  # case.now is when the later step falls due
        row = NS(created_at=case.now - timedelta(seconds=later))
        patch.setattr(module.EventPayoutObligation, "objects", NS(
            select_related=lambda *a: NS(filter=lambda **k: NS(first=lambda: row))))
        due = now >= case.now
        for offset in (first, later):
            schedule = NS(subject=module.identity(row), due_at=row.created_at, offset_seconds=offset,
                          kind=f"details:{offset}")
            expected = None if offset == first and due else row
            assert module.resolve(NS(), schedule, now) is expected, (case.name, now, offset)
        schedule.due_at = row.created_at + EDGE  # another obligation instant: the stored one must match
        assert module.resolve(NS(), schedule, now) is None, case.name


_P = premise_entry
CASES = dict((
    _P("makerspaces.financial_year", "start_month", start_month),
    _P("space_controls.models", "SpaceControlState.has_schedule", has_schedule),
    _P("managed_hosting.serializers", "HostingPlanAssignmentSerializer.get_trial_expired", trial_expired),
    _P("makerspaces.models_membership_plans", "MembershipPlan.effective_grace_days", grace_days),
    _P("makerspaces.reminder_policy", "validate_reminder_lead_hours", lead_hours),
    _P("notifications.envelope_push_leases", "due_deliveries", due_deliveries),
    _P("evidence.checks", "check_evidence_retention_settings"),
    _P("evidence.serializers", "EvidenceRetentionPatchSerializer.validate_abandoned_upload_retention_days"),
    _P("managed_hosting.enforcement", "monthly_refusal"),
    _P("maintenance.meters", "meter_due"),
    _P("hardware_requests.notifications_p2_reminders", "eligible"),
    _P("hardware_requests.notifications_loans", "eligible_renewal"),
    _P("hardware_requests.notifications_p2_requests", "eligible"),
    _P("hardware_requests.notification_outcome_contact", "_row"),
    _P("hardware_requests.notification_outcomes", "eligible"),
    (key("payments.event_payouts.reminders", "resolve"), payout_reminder_step),
    _P("payments.pricing.adapters", "_membership_defaults"),
    _P("payments.pricing.build_other", "membership_lines"),
    _P("makerspaces.membership_payments", "create_for_active_membership"),
    _P("payments.models_payment", "Payment.save"),
    _P("inventory.equipment_picker", "RequestableProductSerializer.to_representation"),
))
DATABASE_CASES = {key for key in CASES if key.endswith("::due_deliveries")}

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_c_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/hardware_requests/notification_outcomes.py::eligible",  # hardware_requests.notification_outcomes.current_subject
)}
# ``_row`` was folded into ``current_subject``; its premise now runs on the caller that took its place.
MOVED_CASES.update((_P("hardware_requests.notification_outcome_contact", "prepare"),))
del CASES["apps/hardware_requests/notification_outcome_contact.py::_row"]
MOVED_DATABASE = set(MOVED_CASES) & set(DATABASE_CASES)
DATABASE_CASES = set(DATABASE_CASES) - set(MOVED_CASES)

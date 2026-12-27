"""The same three questions for every reminder path, database-free (decision 2398).

1. After a failure: is the step retried at a growing distance, a limited number of times, under an incident that
   closes with the reason? Every path goes through ``reminder_handover``.
2. After a pause, when two steps of one item are due together: does only the latest go out, if still true?
3. After the quiet hours: does the person get one mail for the item, not two?
"""
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone as utc
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

import pytest

from apps.bookings import notification_sources as booking_mail, reminders as bookings
from apps.event_reimbursements import reminders as reimbursements
from apps.events import notification_sources as event_mail, reminders as events
from apps.events.staged_forms import reminders as stage_forms
from apps.hardware_requests import loan_reminders as loans
from apps.integrations.reminder_nudges import reminder_sources
from apps.maintenance import reminders as maintenance
from apps.operations import reminder_handover as handover, reminder_registry, reminder_services, reminder_sweeper
from apps.payments.event_payouts import reminders as payouts

AT = datetime(2026, 3, 10, 12, tzinfo=utc.utc)
EARLY, LATE = -86400, -7200
SPACE = NS(pk=1, timezone="UTC")


def _rows(found):
    rows = MagicMock()
    rows.first.return_value = found
    rows.filter.return_value = rows.select_related.return_value = rows
    rows.exclude.return_value.exists.return_value = rows.exists.return_value = False
    return rows


def _step(offset, **extra):
    return NS(kind="starts", offset_seconds=offset, subject="7:x", due_at=AT, **extra)


def _booking(offset, now):
    row = NS(pk=7, starts_at=AT, member_id=3, space=NS(makerspace=SPACE))
    with patch.object(bookings, "reminder_offsets", return_value=(EARLY, LATE)), \
            patch.object(bookings, "_bookings", return_value=_rows(row)), \
            patch.object(bookings, "identity", return_value="7:x"), \
            patch.object(bookings, "occurrence_subject", return_value="7:y"), \
            patch.object(bookings, "_effective_toggle", return_value=True), \
            patch.object(bookings, "notification_account", return_value=NS()), \
            patch.object(bookings.rbac, "scope_for_scheduled_work", return_value=_rows(None)):
        return bookings._eligible(SPACE, _step(offset), now)


def _event(offset, now):
    row = NS(event=NS(starts_at=AT, makerspace=SPACE), member_id=3)
    with patch.object(events, "reminder_offsets", return_value=(EARLY, LATE)), \
            patch.object(events, "_registrations", return_value=_rows(row)), \
            patch.object(events, "fresh_signup", return_value=False), \
            patch.object(events, "module_enabled", return_value=True), \
            patch.object(events, "_recipient", return_value=NS()):
        return events._eligible(SPACE, _step(offset), now)


def _loan(offset, now):
    loan = NS(pk=7, return_reminder_sent_at=None, return_due_at=AT)
    reminder = NS(kind="borrower", offset_seconds=offset, subject="7:x", due_at=AT)
    with patch.object(loans, "_offsets", return_value=(EARLY, LATE)), \
            patch.object(loans, "_subject", return_value="7:x"), \
            patch.object(loans, "_rows", return_value=_rows(loan)):
        return loans._current(SPACE, reminder, now)


def _stage_form(offset, now):
    row = NS(effective_due_at=AT, opens_at=AT - timedelta(days=9), event=NS(status="published"))
    model = NS(objects=_rows(row))
    schedule = NS(subject="stage-assignment:7:due:x", due_at=AT, offset_seconds=offset)
    with patch.object(stage_forms, "StageFormAssignment", model), \
            patch.object(stage_forms, "identity", return_value=schedule.subject), \
            patch.object(stage_forms, "participation_live", return_value=True), \
            patch.object(stage_forms, "_offsets", return_value=(EARLY, LATE)):
        return stage_forms.resolve(SPACE, schedule, now)


def _reimbursement(offset, now):
    row = NS(accept_by=AT, offered_at=AT - timedelta(days=9),
             request=NS(member_id=3, event=NS(status="published")))
    schedule = NS(subject="award:7:a:b", due_at=AT, offset_seconds=offset)
    with patch.object(reimbursements, "GrantAward", NS(objects=_rows(row))), \
            patch.object(reimbursements, "award_identity", return_value=schedule.subject), \
            patch.object(reimbursements, "reminder_offsets", return_value=(EARLY, LATE)), \
            patch.object(reimbursements, "eligible_owner", return_value=True), \
            patch("apps.makerspaces.servability.is_servable", return_value=True), \
            patch("apps.makerspaces.platform.module_enabled", return_value=True):
        return reimbursements.resolve(SPACE, schedule, now, award=True)


def _payout(offset, now):
    # Its steps count forward from the day the obligation was raised.
    step = offset + 86400
    row = NS(created_at=AT + timedelta(seconds=EARLY))
    schedule = NS(subject="obligation:00000000-0000-0000-0000-000000000007:version:1", due_at=row.created_at, offset_seconds=step,
                  kind=f"details:{step}")
    model = NS(objects=_rows(row))
    with patch.object(payouts, "EventPayoutObligation", model), \
            patch.object(payouts, "identity", return_value=schedule.subject), \
            patch.object(payouts, "needs_details", return_value=True), \
            patch("apps.integrations.notification_money_timing.offsets",
                  return_value=(EARLY + 86400, LATE + 86400)):
        return payouts.resolve(SPACE, schedule, now)


PATHS = {"loans": _loan, "bookings": _booking, "events": _event, "stage_forms": _stage_form,
         "reimbursements": _reimbursement, "payout_details": _payout}


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("now,sent", [
    (AT + timedelta(seconds=EARLY + 60), [EARLY]),
    (AT + timedelta(seconds=LATE + 60), [LATE]),
], ids=["only_the_early_step_is_due", "both_due_after_a_pause"])
def test_only_the_latest_due_step_goes_out(path, now, sent):
    due = [offset for offset in (EARLY, LATE) if AT + timedelta(seconds=offset) <= now]
    assert [offset for offset in due if PATHS[path](offset, now)] == sent


def test_maintenance_drops_a_missed_advance_notice():
    # Fees take the latest ladder step only: that table needs a database (test_reminder_states.PAYMENT).
    schedule = NS(next_due=(AT - timedelta(days=2)).date(), machine=NS(name="Saw"))
    reminder = NS(kind="due_soon", offset_seconds=0, subject="7:x", due_at=AT)
    with patch.object(maintenance, "_reminder_schedule", return_value=schedule), \
            patch.object(maintenance, "reminder_time", return_value=AT), \
            patch.object(maintenance, "to_local", return_value=AT):
        assert maintenance.build(SPACE, reminder, AT, utc.utc) is None


@pytest.mark.parametrize("now,kept", [(AT + timedelta(seconds=EARLY + 60), True),
                                      (AT + timedelta(seconds=LATE + 60), False)])
def test_a_mail_held_over_the_quiet_hours_gives_way_to_the_later_step(now, kept):
    row = NS(pk=7, member_id=3, status="confirmed", starts_at=AT, space=NS(makerspace=SPACE))
    envelope = NS(audience="requester", recipient_id=3, context={"offset_seconds": EARLY, "booking_id": 7})
    with patch.object(booking_mail, "_booking", return_value=row), \
            patch.object(booking_mail.timezone, "now", return_value=now), \
            patch("apps.bookings.notifications._effective_toggle", return_value=True), \
            patch("apps.makerspaces.reminder_policy.reminder_offsets", return_value=(EARLY, LATE)), \
            patch("apps.bookings.communication_recipients.notification_account", return_value=NS()):
        assert booking_mail.reminder_eligible(envelope) is kept


def test_both_membership_nudges_wait_out_the_quiet_hours():
    waits = {source.key: source.waits_for_quiet_hours for source in reminder_sources()}
    assert waits["membership.payment_pending"] and waits["membership.grace_ending"]


class _Row:
    def __init__(self):
        self.pk, self.attempts, self.state, self.remind_at = 7, 0, "pending", AT

    def save(self, update_fields):
        pass


def test_a_failing_step_backs_off_gives_up_and_closes_its_incident():
    row, reported, finished = _Row(), [], []
    rows = MagicMock()
    rows.select_for_update.return_value.filter.return_value.first.return_value = row
    rows.alias.return_value.filter.return_value.exists.return_value = False
    source = NS(key="loans.return")
    delays, now = [], AT  # the first try may come long after the step was planned: a paused space
    with patch.object(handover, "_reminder_write", return_value=nullcontext()), \
            patch.object(handover, "lock_makerspaces"), patch.object(handover, "_reminders", return_value=rows), \
            patch.object(handover, "complete_reminder", side_effect=lambda **kw: finished.append(kw["failed"])), \
            patch("apps.integrations.operation_failure_policy.is_open", return_value=True), \
            patch("apps.integrations.operation_failure_policy.safely",
                  side_effect=lambda **kw: reported.append(kw.get("closed_reason", ""))):
        while not finished:
            handover.keep_due(SPACE, source, row.pk, now)
            delays.append(row.remind_at - now)
            row.state, now = "pending", row.remind_at
    assert delays == [handover.RETRY * 2 ** n for n in range(handover.MAX_ATTEMPTS)]
    assert finished == [True] and reported == [""] * handover.MAX_ATTEMPTS + ["gave_up"]


def test_discovery_keeps_the_retry_time_of_a_step_whose_due_time_did_not_move():
    rows, row = MagicMock(), NS(pk=7)
    rows.get_or_create.return_value = (row, False)
    with patch.object(reminder_services, "_reminder_write", return_value=nullcontext()), \
            patch.object(reminder_services, "_reminders", return_value=rows):
        reminder_services.schedule_reminders(makerspace=SPACE, source="s", subject="7", kind="k", due_at=AT)
    rows.filter.return_value.exclude.assert_called_once_with(due_at=AT)


@pytest.mark.parametrize("now,kept", [(AT + timedelta(seconds=EARLY + 60), True),
                                      (AT + timedelta(seconds=LATE + 60), False)])
def test_an_event_mail_held_over_the_quiet_hours_gives_way_to_the_later_step(now, kept):
    event = NS(status="published", starts_at=AT)
    envelope = NS(audience="requester", recipient_id=3, makerspace=SPACE, makerspace_id=1, source_id=7, event="r",
                  context={"offset_seconds": EARLY, "registration_id": 7, "starts_at": AT.isoformat()})
    with patch.object(event_mail, "_event", return_value=event), \
            patch.object(event_mail, "_owner_space", return_value=1), \
            patch("django.utils.timezone.now", return_value=now), \
            patch("apps.events.notification_envelopes._owner_allowed", return_value=True), \
            patch("apps.makerspaces.reminder_policy.reminder_offsets", return_value=(EARLY, LATE)), \
            patch("apps.events.reminders.fresh_signup", return_value=False), \
            patch("apps.events.models.EventRegistration", NS(objects=_rows(NS(pk=7)), Status=MagicMock())):
        assert event_mail.reminder_eligible(envelope) is kept


# Every registered source and how it keeps to one mail per item. A new source fails here until it is listed.
LATEST_STEP = {"loans.return": "loans", "bookings.booking": "bookings", "events.registration": "events",
               "stage_forms": "stage_forms", "event_reimbursements.award_accept": "reimbursements",
               "event_reimbursements.claim_due": "reimbursements", "finance.event_payout_details": "payout_details"}
OWN_RULE = {"payments.due", "membership.renewal", "maintenance.due"}  # see their own tables
ONE_STEP = {"notifications.deferred", "inventory.back_available", "stocktake.scheduled", "loans.escalation",
            "membership.admission_payment", "membership.grace_ending", "membership.payment_pending",
            "membership.application_waiting", "machines.certification_expiry", "machines.certification_digest",
            "maintenance.meter", "maintenance.incident_actions", "events.rsvp_deadline"}


def _keys():
    return [source.key for source in reminder_registry.registered_sources()]


def test_every_source_says_how_it_keeps_to_the_latest_step():
    listed = set(LATEST_STEP) | OWN_RULE | ONE_STEP
    other = {key for key in _keys() if key not in listed and not key.startswith(("events.", "maintenance."))}
    assert not other and set(LATEST_STEP.values()) == set(PATHS)


@pytest.mark.parametrize("source", reminder_registry.registered_sources(), ids=lambda source: source.key)
@pytest.mark.parametrize("left,closes", [(False, True), (True, False)], ids=["nothing_due", "a_step_still_due"])
def test_every_source_closes_its_incident_by_what_is_left_due(source, left, closes):
    rows, reported = MagicMock(), []
    rows.alias.return_value.filter.return_value.exists.return_value = left
    with patch.object(handover, "_reminders", return_value=rows), \
            patch("apps.integrations.operation_failure_policy.is_open", return_value=True), \
            patch("apps.integrations.operation_failure_policy.safely",
                  side_effect=lambda **kw: reported.append((kw["integration"], kw["closed_reason"]))):
        handover.close_if_settled(SPACE, source, AT, closed="no_longer_due")
    assert reported == ([(f"reminder:{source.key}", "no_longer_due")] if closes else [])


def test_a_sweep_pass_closes_without_any_step_being_handed_over():
    """A moved or pre-counter step never settles by itself: the pass looks at the incident."""
    source = NS(key="machines.certification_expiry", waits_for_quiet_hours=False)
    with patch.object(reminder_sweeper, "_run_source"), \
            patch.object(reminder_sweeper, "_source_enabled", return_value=True), \
            patch.object(reminder_sweeper.reminder_registry, "registered_sources", return_value=(source,)), \
            patch.object(reminder_sweeper, "fanout_tenant_write", return_value=nullcontext(True)), \
            patch.object(reminder_sweeper.bounded, "page", return_value=[SPACE]), \
            patch.object(reminder_sweeper.bounded, "items", side_effect=list), \
            patch.object(reminder_sweeper.bounded, "limit", side_effect=lambda value: value), \
            patch.object(reminder_sweeper.rbac, "scope_for_scheduled_work"), \
            patch.object(reminder_sweeper, "to_local", return_value=AT), \
            patch.object(reminder_sweeper.transaction, "get_connection", return_value=NS(in_atomic_block=False)), \
            patch.object(reminder_sweeper.transaction, "get_autocommit", return_value=True), \
            patch.object(handover, "close_if_settled") as close:
        reminder_sweeper.run_reminder_sweep(now=AT, limit=5, source_keys=[source.key])
    close.assert_called_once_with(SPACE, source, AT, closed="no_longer_due")

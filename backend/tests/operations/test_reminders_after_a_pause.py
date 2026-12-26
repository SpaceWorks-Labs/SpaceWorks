"""After a pause or an update a person gets one reminder per item, and no debt goes silent (decision 2398)."""
from datetime import datetime, timedelta, timezone as utc
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from apps.makerspaces.membership_renewal_reminders import _steps, build, discover
from apps.makerspaces.membership_renewals import grace_end
from apps.operations.models_reminders import ReminderSchedule
from apps.operations.reminder_services import schedule_reminders
from apps.payments.models import MakerspaceBillingSettings
from apps.payments.reminders import _steps as _payment_steps
from tests.hardware_requests.test_loan_reminder_ladder import setup_loan
from tests.makerspaces.test_membership_renewal_automation import renewal_setup  # noqa: F401
from tests.payments.test_billing_due_p5 import new_charge
from tests.payments.test_payment_reminders_p6 import deliveries, reminder_space, run_reminder_sweep  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)
DAY = timedelta(days=1)


@pytest.fixture(autouse=True)
def local_mail(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"


@pytest.mark.parametrize("before_update", [False, True], ids=["long_pause", "old_rows"])
def test_a_long_overdue_loan_is_reminded_once(before_update, mailoutbox):
    now = timezone.now()
    space, _, _, _, loan, policy, _ = setup_loan(f"pause-loan-{int(before_update)}", due_at=now - 30 * DAY)
    policy.loan_reminder_offsets_hours = [-24, 0, 72]
    policy.save()
    if before_update:  # 0.9.x sent its one reminder at the due time and left only this mark
        loan.return_reminder_sent_at = now - 30 * DAY
        loan.save(update_fields=["return_reminder_sent_at"])
    assert run_reminder_sweep(now=now)["dispatched"] == 1
    assert run_reminder_sweep(now=now + timedelta(hours=1))["dispatched"] == 0
    assert len(mailoutbox) == 1 and "overdue" in mailoutbox[0].body
    assert not ReminderSchedule.objects.filter(makerspace=space, state="pending").exists()


@pytest.mark.parametrize("after", [[], [7]], ids=["no_later_step", "default_ladder"])
def test_an_old_unpaid_charge_is_reminded_once_as_overdue(after, deliveries):  # noqa: F811
    space, payer = reminder_space(f"pause-debt-{len(after)}")
    MakerspaceBillingSettings.objects.create(makerspace=space, reminder_days_after=after)
    due = datetime(2026, 3, 10, 12, tzinfo=utc.utc)  # an old row, long past every step
    new_charge(space, payer, due_at=due)
    emails, _ = deliveries
    emails.clear()
    now = due + 200 * DAY
    assert run_reminder_sweep(now=now)["dispatched"] == 1
    assert run_reminder_sweep(now=now + DAY)["dispatched"] == 0
    assert len(emails) == 1 and "payment overdue" in emails[0]["text_body"]


def _due_messages(space, term, now):
    for kind, at in _steps(space, term):
        schedule_reminders(makerspace=space, source="membership.renewal", subject=str(term.pk),
                           kind=kind, due_at=at)
    rows = ReminderSchedule.objects.filter(makerspace=space, source="membership.renewal", remind_at__lte=now)
    return [row.kind for row in rows if build(space, row, now, ZoneInfo("UTC")) is not None]


def test_a_pause_over_the_whole_renewal_ladder_leaves_one_notice(renewal_setup):  # noqa: F811
    space, _, _, _, term = renewal_setup
    now = grace_end(term) + 5 * DAY
    assert _due_messages(space, term, now) == ["lapsed"]
    assert _due_messages(space, term, now) == ["lapsed"]  # the same answer, whenever it is asked
    assert _due_messages(space, term, grace_end(term) + 60 * DAY) == []


def test_each_renewal_step_is_sent_on_its_own_day(renewal_setup):  # noqa: F811
    space, _, _, _, term = renewal_setup
    steps = dict(_steps(space, term))
    for kind, at in steps.items():
        assert _due_messages(space, term, at) == [kind], kind


@pytest.mark.parametrize("hold", [
    ("checkout_coordination.settlement_in_progress", "checkout_coordination.settlement_pending_ids"),
    ("checkout_subject.subject_is_cancelled", None)], ids=["open_claim", "closed_subject"])
def test_a_step_that_waits_is_sent_once_the_hold_ends(hold, deliveries):  # noqa: F811
    space, payer = reminder_space(f"wait-{'claim' if hold[1] else 'subject'}")
    due = datetime(2026, 3, 10, 12, tzinfo=utc.utc)
    payment = new_charge(space, payer, due_at=due)
    at, offsets = _payment_steps(space, payment)
    schedule_reminders(makerspace=space, source="payments.due", subject=str(payment.pk), kind="day:0",
                       due_at=at, offsets=(offsets[-1],))
    emails, _ = deliveries
    emails.clear()
    single, listed = hold
    with patch(f"apps.payments.{single}", return_value=True), \
            patch("apps.payments.checkout_coordination.settlement_pending_ids",
                  return_value=[payment.pk] if listed else []):
        assert run_reminder_sweep(now=due + 30 * DAY)["dispatched"] == 0
        assert run_reminder_sweep(now=due + 31 * DAY)["dispatched"] == 0
    assert not emails
    assert run_reminder_sweep(now=due + 40 * DAY)["dispatched"] == 1
    assert run_reminder_sweep(now=due + 41 * DAY)["dispatched"] == 0
    assert len(emails) == 1 and "payment overdue" in emails[0]["text_body"]


@pytest.mark.parametrize("already_sent", [False, True], ids=["planned", "partly_sent"])
def test_a_moved_end_plans_the_renewal_notices_again(already_sent, renewal_setup):  # noqa: F811
    space, _, _, _, term = renewal_setup
    now = term.ends_at - 20 * DAY

    def plan():
        for step in discover(space, now, 100, None):
            schedule_reminders(makerspace=space, source="membership.renewal", subject=step.subject,
                               kind=step.kind, due_at=step.due_at, offsets=step.offsets)

    plan()
    rows = ReminderSchedule.objects.filter(makerspace=space, source="membership.renewal")
    old = rows.get(kind="day:-14")
    if already_sent:
        rows.filter(pk=old.pk).update(state="completed", claim_token=uuid4(), claimed_at=now, completed_at=now)
    type(term).objects.filter(pk=term.pk).update(ends_at=term.ends_at + 30 * DAY)
    term.refresh_from_db()
    stale = rows.get(kind="day:-7")
    assert build(space, stale, stale.remind_at, ZoneInfo("UTC")) is None
    assert not rows.exists()
    plan()
    assert {(row.kind, row.due_at) for row in rows} == set(_steps(space, term))
    fresh = rows.get(kind="day:-14")
    assert build(space, fresh, fresh.remind_at, ZoneInfo("UTC")).event == "renewal_due"

"""Reminders over states and times: each pass hands over exactly the step due now, once (decision 2398)."""
from contextlib import ExitStack
from datetime import datetime, time, timedelta, timezone as utc
from unittest.mock import patch
from uuid import uuid4

import pytest

from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.models_timing import NotificationTimingPolicy
from apps.makerspaces.membership_renewal_reminders import _steps
from apps.operations.models_reminders import ReminderSchedule
from apps.operations.reminder_services import schedule_reminders
from apps.payments.models import MakerspaceBillingSettings
from tests.makerspaces.test_membership_renewal_automation import renewal_setup  # noqa: F401
from tests.payments.test_billing_due_p5 import new_charge
from tests.payments.test_payment_reminders_p6 import deliveries, reminder_space, run_reminder_sweep  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)


@pytest.fixture(autouse=True)
def local_mail(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"


def _toggle(space, feature, on):
    space.enabled_features = sorted(set(space.enabled_features) - {feature} | ({feature} if on else set()))
    space.save(update_fields=["enabled_features"])


def _old_row(space, source, subject, kind, at, sent):
    """A row as written before the end date was part of the key."""
    row, = schedule_reminders(makerspace=space, source=source, subject=subject, kind=kind, due_at=at)
    if sent:
        ReminderSchedule.objects.filter(pk=row.pk).update(
            state="completed", claim_token=uuid4(), claimed_at=at, completed_at=at)


# Each line: ("run", step, hours after it, expected notices) or a change of state.
def run(step, *expected, after=0):
    return ("run", step, after * HOUR, list(expected))


RENEWAL = {
    "normal": [run("day:-14", "day:-14"), run("day:-14", after=1), run("day:-7", "day:-7"),
               run("day:-1", "day:-1"), run("day:0", "day:0"), run("grace_started", "grace_started"),
               run("day:1", "day:1"), run("day:2", "day:2"), run("lapsed", "lapsed"), run("lapsed", after=25)],
    "paused_before_the_end": [run("day:-14", "day:-14"), ("move", 30), run("day:-14", "day:-14"),
                              run("day:-7", "day:-7")],
    "pause_ends_after_the_old_lapse": [run("lapsed", "lapsed"), ("move", 40), run("day:-14", "day:-14"),
                                       run("lapsed", "lapsed")],
    "corrected_to_an_earlier_end": [run("day:-7", "day:-7"), ("move", -3), run("day:-1", "day:-1")],
    "grace_raised": [run("day:2", "day:2"), ("grace", 10), run("day:2", after=1), run("lapsed", "lapsed")],
    # More grace after the lapse notice is a new, later round: the text names a new date.
    "grace_raised_after_the_lapse": [run("lapsed", "lapsed"), ("grace", 10), run("lapsed", "lapsed"),
                                     run("lapsed", after=1)],
    "grace_lowered": [run("day:1", "day:1"), ("grace", 1), run("lapsed", "lapsed"), run("lapsed", after=1)],
    "module_off_for_months": [("off",), run("day:-7"), run("lapsed"), ("on",), run("lapsed", after=24 * 90)],
    "module_back_within_the_month": [("off",), run("lapsed"), ("on",), run("lapsed", "lapsed", after=48)],
    "old_rows_already_sent": [("old", "day:-14", True), run("day:-14"), run("day:-7", "day:-7")],
    "old_rows_still_pending": [("old", "day:-7", False), run("day:-7", "day:-7"), run("day:-7", after=1)],
    "old_lapse_row_then_a_later_end": [("old", "lapsed", True), run("lapsed"), ("move", 40),
                                       run("day:-14", "day:-14"), run("lapsed", "lapsed")],
    "quiet_at_midnight": [("quiet",), run("day:-7"), run("day:-7", "day:-7", after=10)],
}


@pytest.mark.parametrize("lines", RENEWAL.values(), ids=RENEWAL)
def test_renewal_notices(lines, renewal_setup):  # noqa: F811
    space, _, _, _, term = renewal_setup
    seen = set()
    with patch("django.core.mail.backends.locmem.EmailBackend.send_messages", lambda self, mails: len(mails)):
        for number, (action, *given) in enumerate(lines):
            if action == "run":
                step, after, expected = given
                term.refresh_from_db()
                moment = dict(_steps(space, term))[step] + after
                # The clock is the pass's: the outbox checks a notice's window against it.
                with patch("django.utils.timezone.now", return_value=moment):
                    run_reminder_sweep(now=moment)
                assert _new_in_outbox(space, seen) == expected, (number, step)
                continue
            if action == "move":
                type(term).objects.filter(pk=term.pk).update(
                    ends_at=term.ends_at + given[0] * DAY, grace_until=None)
            elif action == "grace":
                type(term).objects.filter(pk=term.pk).update(grace_until=term.ends_at + given[0] * DAY)
            elif action == "old":
                kind, was_sent = given
                _old_row(space, "membership.renewal", str(term.pk), kind,
                         dict(_steps(space, term))[kind], was_sent)
            elif action == "quiet":
                _quiet(space)
            else:
                _toggle(space, "membership.lifecycle_mail", action == "on")
            term.refresh_from_db()


def _new_in_outbox(space, seen):
    """The renewal steps whose notice reached the member's outbox since the last look."""
    kinds = []
    rows = NotificationEnvelope.objects.filter(makerspace=space, audience="requester").order_by("pk")
    for envelope in rows.exclude(pk__in=seen):
        seen.add(envelope.pk)
        step = ReminderSchedule.objects.filter(
            pk=envelope.context.get("reminder_id"), source="membership.renewal").first()
        if step is not None:
            kinds.append(step.kind)
    return kinds


def _quiet(space):
    _toggle(space, "notifications.quiet_hours", True)
    NotificationTimingPolicy.objects.create(
        makerspace=space, channels=["email"], quiet_start=time(22), quiet_end=time(8))


DUE = datetime(2026, 10, 10, 12, tzinfo=utc.utc)


def at(day, *expected, hours=0):
    return ("run", day * DAY + hours * HOUR, list(expected))


PAYMENT = {
    "normal": [at(-3, "soon"), at(-3, hours=1), at(0, "today"), at(3, "overdue"), at(7, "overdue"), at(8)],
    "claim_open_over_the_ladder": [("hold",), at(0), at(10), ("lift",), at(10, "overdue", hours=1), at(11)],
    "claim_rejected_later": [at(-3, "soon"), ("hold",), at(0), at(3), ("lift",), at(4, "overdue"),
                             at(7, "overdue")],
    # Due 12:00; the due-day step opens at midnight, inside the quiet hours 22:00-08:00.
    "claim_during_quiet_hours": [("quiet",), at(0, hours=-11), ("hold",), at(0, hours=-3), ("lift",),
                                 at(0, "today", hours=-2), at(0)],
    "module_off_for_months": [("off",), at(0), at(3), at(7), ("on",), at(90, "overdue"), at(91)],
    "old_rows_already_sent": [("old", -3), at(-3), at(0, "today")],
}


@pytest.mark.parametrize("lines", PAYMENT.values(), ids=PAYMENT)
def test_payment_notices(lines, deliveries):  # noqa: F811
    space, payer = reminder_space(f"states-{uuid4().hex[:8]}")
    space.timezone = "UTC"
    space.save(update_fields=["timezone"])
    MakerspaceBillingSettings.objects.create(
        makerspace=space, reminder_days_before=[3], reminder_days_after=[3, 7], max_reminders=4)
    payment = new_charge(space, payer, due_at=DUE)
    emails, _ = deliveries
    texts = {"soon": "payment due soon", "today": "payment due today", "overdue": "payment overdue"}
    with ExitStack() as held:
        for number, (action, *given) in enumerate(lines):
            if action == "run":
                after, expected = given
                emails.clear()
                run_reminder_sweep(now=DUE + after)
                got = [name for mail in emails for name, text in texts.items() if text in mail["text_body"]]
                assert (got, len(emails)) == (expected, len(expected)), (number, after)
            elif action == "hold":
                hold = ExitStack()
                hold.enter_context(patch("apps.payments.checkout_coordination.settlement_in_progress",
                                         return_value=True))
                hold.enter_context(patch("apps.payments.checkout_coordination.settlement_pending_ids",
                                         return_value=[payment.pk]))
                held.push(hold)
            elif action == "lift":
                hold.close()
            elif action == "quiet":
                _quiet(space)
            elif action == "old":
                _old_row(space, "payments.due", str(payment.pk), f"day:{given[0]}",
                         DUE.replace(hour=0), True)
            else:
                _toggle(space, "billing.reminders", action == "on")

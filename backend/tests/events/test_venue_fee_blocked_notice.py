"""N1: a venue fee that is no longer tried automatically tells the event-money staff once per block."""

from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.events import unit_scope, venue_fee_retry, venue_fee_stopped, venue_fees
from apps.events.models import Event
from apps.events.models_venue_fees import EventVenueFee
from apps.events.orders_errors import OrderRefused
from apps.events.venue_fee_retry import GRACE, attempt_charge, retry_unraised_venue_fees
from apps.events.venue_fee_stopped import stop_over_events
from apps.notifications.models_inbox import NotificationInboxRow
from apps.payments.money import money_text
from tests.events.orders_helpers import l6_space, make_staff, verified
from tests.events.test_venue_fee_retry_sweep import _event, _fee

pytestmark = pytest.mark.django_db
EVENT = "events.venue_fee_blocked"


def _rows(space):
    return NotificationInboxRow.objects.filter(makerspace=space, event=EVENT)


def _space(slug):
    space = l6_space(slug)
    space.enabled_modules = sorted(set(space.enabled_modules) | {"notifications"})
    space.save(update_fields=["enabled_modules"])
    return space


def test_a_blocked_fee_tells_event_staff_once_and_again_only_after_a_repair(monkeypatch, django_capture_on_commit_callbacks):
    space = _space("n1-venue-fee")
    staff, organiser = make_staff(space), verified("n1-organiser")
    event = _event(space)
    fee = _fee(event, organiser)

    def refuse(*args, **kwargs):
        raise OrderRefused("payer_not_eligible", "no")

    monkeypatch.setattr(venue_fees, "charge", refuse)

    def attempt():
        fee.refresh_from_db()
        with django_capture_on_commit_callbacks(execute=True):
            attempt_charge(fee, actor=None)

    attempt()
    assert set(_rows(space).values_list("user_id", flat=True)) == {staff.pk}
    row = _rows(space).get()
    assert row.feature == "events" and row.link.endswith(f"/admin/events?event={event.pk}&eventTab=tickets")
    attempt()  # still blocked: not said again
    assert _rows(space).count() == 1
    type(fee).objects.filter(pk=fee.pk).update(charge_retry_blocked=False)  # saved again on the ticketing page
    attempt()
    assert _rows(space).count() == 2


def test_a_failure_that_will_be_retried_says_nothing(monkeypatch, django_capture_on_commit_callbacks):
    space = _space("n1-venue-retry")
    make_staff(space)
    fee = _fee(_event(space), verified("n1-retry"))

    def down(*args, **kwargs):
        raise RuntimeError("provider down")

    monkeypatch.setattr(venue_fees, "charge", down)
    with django_capture_on_commit_callbacks(execute=True):
        attempt_charge(fee, actor=None)
    assert not _rows(space).exists()


@pytest.mark.parametrize("status,ends_in,words", [
    ("published", timedelta(hours=-1), "Charge now"),
    ("completed", timedelta(hours=-1), "yourself"),
])
def test_a_fee_that_drops_out_because_the_event_is_over_is_said_once(monkeypatch, django_capture_on_commit_callbacks,
                                                                      status, ends_in, words):
    space = _space(f"n1-over-{status}")
    staff = make_staff(space)
    fee = _fee(_event(space, status=status, ends_in=ends_in), verified(f"n1-over-{status}"))
    monkeypatch.setattr(venue_fees, "charge", lambda *a, **k: pytest.fail("an ended event is not retried"))

    def sweep():
        with django_capture_on_commit_callbacks(execute=True):
            assert retry_unraised_venue_fees() == {"charged": 0, "failed": 0}

    sweep()
    row = NotificationInboxRow.objects.get(makerspace=space, event="events.venue_fee_stopped")
    assert row.user_id == staff.pk and words in row.summary
    sweep()
    # Saving it again clears the block; the fee is still said only once.
    type(fee).objects.filter(pk=fee.pk).update(charge_retry_blocked=False, updated_at=timezone.now() - GRACE * 2)
    sweep()
    assert NotificationInboxRow.objects.filter(makerspace=space, event="events.venue_fee_stopped").count() == 1


def test_a_free_or_cancelled_events_fee_says_nothing(django_capture_on_commit_callbacks):
    space = _space("n1-over-free")
    make_staff(space)
    ended = timedelta(hours=-1)
    free = _fee(_event(space, ends_in=ended), verified("n1-free"))
    type(free).objects.filter(pk=free.pk).update(mode="free", amount=None)
    _fee(_event(space, status="cancelled", ends_in=ended), verified("n1-cancelled"))
    with django_capture_on_commit_callbacks(execute=True):
        retry_unraised_venue_fees()
    assert not NotificationInboxRow.objects.filter(makerspace=space, event="events.venue_fee_stopped").exists()


@pytest.mark.parametrize("count", [6, 300])
def test_a_backlog_is_one_summary_with_count_total_and_the_newest_events(count, django_capture_on_commit_callbacks):
    space = _space(f"n1-backlog-{count}")
    staff = make_staff(space)
    payer = verified(f"n1-backlog-{count}")
    fees = [_fee(_event(space, ends_in=timedelta(hours=-1 - index)), payer) for index in range(count)]
    for index, fee in enumerate(fees[:3]):
        type(fee.event).objects.filter(pk=fee.event_id).update(title=f"Newest {index}")
    with CaptureQueriesContext(connection) as queries, django_capture_on_commit_callbacks(execute=True):
        stop_over_events(space, before=timezone.now(), now=timezone.now())
    rows = NotificationInboxRow.objects.filter(makerspace=space, event="events.venue_fee_stopped")
    row = rows.get()
    assert row.user_id == staff.pk and row.link.endswith("/admin/events")
    assert row.title.startswith(f"{count} venue fees")
    assert f"{money_text(50 * count)}." in row.summary
    assert "Newest 0; Newest 1; Newest 2." in row.summary
    assert EventVenueFee.objects.filter(makerspace=space, charge_retry_blocked=True).count() == count
    # Apart from each fee's own audit row, the queries do not grow with the backlog.
    reads = [query for query in queries.captured_queries if "audit_auditlog" not in query["sql"].lower()]
    assert len(reads) <= 75, len(reads)  # 68 for 6 fees and for 300
    with django_capture_on_commit_callbacks(execute=True):
        stop_over_events(space, before=timezone.now(), now=timezone.now())
    type(fees[0]).objects.filter(makerspace=space).update(charge_retry_blocked=False)
    with django_capture_on_commit_callbacks(execute=True):
        stop_over_events(space, before=timezone.now(), now=timezone.now())
    assert rows.count() == 1


def test_where_no_one_sees_every_payer_single_notices_go_out_a_few_per_sweep(monkeypatch,
                                                                             django_capture_on_commit_callbacks):
    space = _space("n1-units")
    staff = make_staff(space)
    fees = [_fee(_event(space, ends_in=timedelta(hours=-1 - index)), verified(f"n1-unit-{index}")) for index in range(7)]
    mine = {fee.payer_id for fee in fees[:6]}  # limited to a unit that lacks one payer
    monkeypatch.setattr(unit_scope, "allowed_ids", lambda actor, makerspace_id: mine)
    monkeypatch.setattr(venue_fee_stopped, "SINGLES_PER_SWEEP", 3)
    rows = NotificationInboxRow.objects.filter(makerspace=space, event="events.venue_fee_stopped")

    def sweep():
        with django_capture_on_commit_callbacks(execute=True):
            stop_over_events(space, before=timezone.now(), now=timezone.now())

    sweep()
    assert rows.count() == 3 and set(rows.values_list("user_id", flat=True)) == {staff.pk}
    assert EventVenueFee.objects.filter(makerspace=space, charge_retry_blocked=True).count() == 3
    sweep()
    sweep()
    assert rows.count() == 6  # each fee they may see, once; the seventh has no reader
    assert len(set(rows.values_list("link", flat=True))) == 6
    assert EventVenueFee.objects.filter(makerspace=space, charge_retry_blocked=True).count() == 7


def test_a_fault_in_the_stopped_step_does_not_stop_the_charges(monkeypatch):
    space = _space("n1-fault")
    _fee(_event(space), verified("n1-fault"))
    calls = []
    monkeypatch.setattr(venue_fees, "charge", lambda event, *, actor: calls.append(event.pk))

    def broken(*args, **kwargs):
        raise RuntimeError("rate card")

    monkeypatch.setattr(venue_fee_retry, "stop_over_events", broken)
    assert retry_unraised_venue_fees() == {"charged": 1, "failed": 1}
    assert len(calls) == 1


@pytest.mark.parametrize("mode", ["inherit", "custom"])
def test_an_end_moved_later_is_retried_again(monkeypatch, mode):
    space = _space(f"n1-moved-{mode}")
    fee = _fee(_event(space, ends_in=timedelta(hours=-1)), verified(f"n1-moved-{mode}"))
    if mode == "inherit":  # no rate card: nothing owed, so it was stopped without a notice
        type(fee).objects.filter(pk=fee.pk).update(mode="inherit", amount=None)
    calls = []
    monkeypatch.setattr(venue_fees, "charge", lambda event, *, actor: calls.append(event.pk))
    retry_unraised_venue_fees()
    fee.refresh_from_db()
    assert fee.charge_retry_blocked and not calls
    type(fee).objects.filter(pk=fee.pk).update(updated_at=timezone.now() - GRACE * 2)
    Event.objects.filter(pk=fee.event_id).update(ends_at=timezone.now() + timedelta(days=1))
    assert retry_unraised_venue_fees() == {"charged": 1, "failed": 0}
    assert calls == [fee.event_id]

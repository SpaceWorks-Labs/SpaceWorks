"""N1: a venue fee that is no longer tried automatically tells the event-money staff once per block."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.events import venue_fees
from apps.events.orders_errors import OrderRefused
from apps.events.venue_fee_retry import GRACE, attempt_charge, retry_unraised_venue_fees
from apps.notifications.models_inbox import NotificationInboxRow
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

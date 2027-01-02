"""Round 42 shard 01: the last limits without a case - passes, card mail, open work, reminder steps, card expiry, bills.

Rows one microsecond before, at and after each limit are answered by the function's own query or condition. The
lengths (days, hours) are written here as numbers, so a changed number fails as well as a changed comparison.
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.round11_r40a_00_census_D04 import STEPS, case_of, freeze, row, table
from tests.census.scenarios_census_D04 import EDGE

_DAY = timedelta(days=1)


def without_pass(invoke, case, patch):
    from apps.events.models import Event, EventRegistration
    from apps.makerspaces.models import GuestPass, MakerspaceMembership
    space, since = case.space(), case.now - _DAY

    def signup(pk, ends, created):
        return row(pk, event=NS(makerspace=space, status=Event.Status.PUBLISHED, ends_at=ends),
                   status=EventRegistration.Status.REGISTERED, member=NS(), member_id=pk, created_at=created)

    table(patch, MakerspaceMembership)
    table(patch, GuestPass)
    table(patch, EventRegistration, *[signup(i, case.now + step, since) for i, step in enumerate(STEPS)],
          *[signup(i + 3, case.now + _DAY, since + step) for i, step in enumerate(STEPS)])
    # Still running: only the event that ends later. New enough: signed up at or after the start of the window.
    assert [r.pk for r in invoke(space, now=case.now, since=since)] == [5, 4, 2], case.name


def card_mails(invoke, case, patch):
    from apps.card_designs import notifications
    from apps.events.id_cards import LIVE_EVENT_STATUSES
    from apps.events.models import Event, EventIdCard
    from apps.integrations.models_contract import NotificationEnvelope
    from apps.tenant_migration import space_history
    freeze(case, patch)
    mailed = []
    patch.setattr(space_history, "only_from_here", lambda cards, field: cards)
    patch.setattr(notifications, "card_issued", lambda kind, pk: mailed.append(pk) or NS(scheduled=True))
    table(patch, NotificationEnvelope)
    event = row(1, makerspace_id=8, ends_at=case.now + _DAY, status=sorted(LIVE_EVENT_STATUSES)[0])

    def card(pk, issued):
        return row(pk, event=event, makerspace_id=8, person_id=100 + pk, status=EventIdCard.Status.ACTIVE,
                   issued_at=issued)

    table(patch, EventIdCard, *[card(i, case.now - timedelta(days=7) + step) for i, step in enumerate(STEPS)])
    for step, open_ in zip(STEPS, (False, False, True)):
        mailed.clear()
        event.ends_at = case.now + step
        table(patch, Event, event)
        assert invoke(1) == (2 if open_ else 0), (case.name, step)
        # A card issued exactly seven days ago is still mailed; one microsecond older is not.
        assert sorted(mailed) == ([1, 2] if open_ else []), (case.name, step, mailed)


def open_work(invoke, case, patch):
    from apps.bookings.models import Booking
    from apps.events.models import EventRegistration
    from apps.hardware_requests.models import HardwareRequest
    from apps.machines.models import MachineServiceRequest
    from apps.makerspaces import open_work as module
    from apps.shop.models import ShopOrder
    freeze(case, patch)
    patch.setattr(module, "runtime_active", lambda name: True)
    for model in (HardwareRequest, MachineServiceRequest, ShopOrder):
        table(patch, model)
    for step, live in zip(STEPS, (0, 1, 1)):
        table(patch, Booking, row(1, space=NS(makerspace_id=8), member=NS(), ends_at=case.now + step,
                                  status=Booking.Status.CONFIRMED))
        places = [row(pk, event=NS(makerspace_id=8, ends_at=case.now + step, status="published"), is_crew=crew,
                      status=EventRegistration.Status.REGISTERED) for pk, crew in ((1, False), (2, True))]
        table(patch, EventRegistration, *places)  # a crew place is never counted
        counts = invoke(8)
        assert (counts["bookings"], counts["event_places"]) == (live, live), (case.name, step, counts)


def later_step(invoke, case, patch):
    hour = 3600
    for step, due in zip(STEPS, (True, True, False)):
        assert invoke(0, (0, hour), case.now - timedelta(hours=1) + step, case.now) is due, (case.name, step)
    # Only a LATER step supersedes: not the step itself, nor an earlier one.
    assert invoke(hour, (0, hour), case.now - 7 * _DAY, case.now) is False, case.name


def card_over(invoke, case, patch):
    freeze(case, patch)
    for step, over in zip(STEPS, (True, True, False)):
        assert invoke(NS(expires_at=case.now + step)) is over, (case.name, step)
    programme = NS(validity_mode="fixed_date", valid_until=case.date, makerspace=case.space())
    waiting = NS(expires_at=None, status="pending", programme=programme)
    midnight = case.bounds[1]  # the space's clock reaches the day after the programme's last day
    for step, over in zip(STEPS, (False, True, True)):
        patch.setattr("django.utils.timezone.now", lambda at=midnight + step: at)
        assert invoke(waiting) is over, (case.name, step)
        assert invoke(NS(expires_at=None, status="active", programme=programme)) is False, case.name


def bill(invoke, case, patch):
    from apps.payments.models import Payment
    freeze(case, patch)
    for status in ("paid_online", "paid_offline", "waived"):
        for step, overtaken in zip(STEPS, (True, False, False)):
            log = NS(created_at=case.now - timedelta(hours=6) + step)
            assert invoke(log, NS(kind="bill", payment=NS(status=status))) is overtaken, (case.name, step, status)
    paid = NS(kind="bill", payment=NS(status="paid_online"))
    for step in STEPS:
        log = NS(created_at=case.now - timedelta(hours=6) + step)
        assert invoke(log, NS(kind="receipt", payment=paid.payment)) is False, case.name
    fresh = NS(created_at=case.now + EDGE)
    assert invoke(fresh, NS(kind="bill", payment=NS(status=Payment.Status.CANCELED))) is True, case.name


CASES = dict((
    case_of("events.guest_pass_reconcile", "_without_pass", without_pass),
    case_of("events.id_cards_mail", "send_card_mails", card_mails),
    case_of("makerspaces.open_work", "_counts", open_work),
    case_of("operations.reminder_types", "superseded", later_step),
    case_of("id_programmes.invites", "_over", card_over),
    case_of("payments.document_delivery", "bill_overtaken", bill),
))

"""Round 23 shard 13 (decisions 627, 760): ticket transfers on the CX world (``round11_r23_world_cx.cx_world``), New York space, real commands.

* ``transfers.offer_transfer``  the offer expires at ``min(now + 7 ELAPSED days, event start)`` (exact instant, both branches)
* ``transfers._accept``         a pending offer is accepted while ``now < expires_at`` and refused ``claim_invalid`` from the expiry instant
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.round11_r23_world_cx_census_D04 import DAY, cx_world, freeze, probes
from tests.census.scenarios_census_D04 import key

HOUR = timedelta(hours=1)


def _setup(w):
    from apps.accounts.models import User
    from apps.events.models import Event, EventRegistration, EventSalesSettings
    from tests.events.checkin_helpers import make_member
    EventSalesSettings.objects.update_or_create(event=w.event, defaults={"makerspace": w.space, "transfers_allowed": True, "transfer_cutoff_hours": 0})
    Event.objects.filter(pk=w.event.pk).update(starts_at=w.end + 10 * DAY, ends_at=w.end + 11 * DAY)  # the transfer window is open
    registration = EventRegistration.objects.get(pk=w.rows["registration"].pk)
    EventRegistration.objects.filter(pk=registration.pk).update(status="registered")
    recipient = make_member(w.space, "r23" + uuid4().hex[:8])
    User.objects.filter(pk=recipient.pk).update(email_verified_at=w.end - 30 * DAY)
    recipient.refresh_from_db()
    return EventRegistration.objects.get(pk=registration.pk), recipient


def offer(scenario, patch):
    from apps.events.models import Event, EventTicketTransfer
    from apps.events.transfers import OFFER_DAYS, offer_transfer
    with cx_world(scenario, patch) as w:
        registration, recipient = _setup(w)
        at = w.end
        for starts, expected in ((at + 30 * DAY, at + timedelta(days=OFFER_DAYS)), (at + 3 * HOUR, at + 3 * HOUR)):
            Event.objects.filter(pk=w.event.pk).update(starts_at=starts, ends_at=starts + 2 * HOUR)
            registration = type(registration).objects.get(pk=registration.pk)
            freeze(patch, at)
            row = offer_transfer(registration, actor=registration.member, to_email=recipient.email)
            assert row.expires_at == expected, (scenario.name, starts, row.expires_at)
            assert EventTicketTransfer.objects.filter(registration=registration, status="pending").count() == 1, scenario.name


def accept(scenario, patch):
    from apps.events.models import EventTicketTransfer
    from apps.events.orders_attendees import token_digest
    from apps.events.orders_errors import OrderRefused
    from apps.events.transfers import _accept
    from django.http import Http404
    with cx_world(scenario, patch) as w:
        registration, recipient = _setup(w)
        for at, dead in zip(probes(scenario)[1], (False, True, True), strict=True):
            token = uuid4().hex
            transfer = EventTicketTransfer.objects.create(makerspace=w.space, registration=registration, from_member=registration.member,
                to_email=recipient.email.strip().lower(), token_digest=token_digest(token), expires_at=w.end)
            freeze(patch, at)
            try:
                row = _accept(registration, member=recipient, actor=recipient, transfer_id=transfer.pk, transfer_token_digest=token_digest(token))
                refused = False
            except OrderRefused as error:
                assert error.code == "claim_invalid", (scenario.name, at, error.code)
                refused = True
            except Http404:  # the write boundary's own preflight lookup (``get_object_or_404``) already filters ``expires_at > now``
                refused = True
            assert refused is dead, (scenario.name, at)
            if not refused:
                assert row.member_id == recipient.pk, (scenario.name, at)
            registration = type(registration).objects.get(pk=registration.pk)
            if not refused:
                type(registration).objects.filter(pk=registration.pk).update(member=w.rows["registration"].member)
                registration = type(registration).objects.get(pk=registration.pk)
            EventTicketTransfer.objects.filter(registration=registration).delete()


CASES = {
    key("events.transfers", "offer_transfer"): offer,
    key("events.transfers", "_accept"): accept,
}
DATABASE_CASES = set(CASES)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/events/transfers.py::offer_transfer",  # transfers.offer_transfer_once
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)

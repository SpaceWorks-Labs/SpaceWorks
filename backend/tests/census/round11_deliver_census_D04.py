"""KIOSK-FIX part 2 (decisions 627, 760, 1004): ``integrations.dispatch_delivery._deliver`` stamps ``sent_at`` at the request clock.

The faithful world is the booking-broadcast one of tests/bookings/test_bk_d_*: a real tenant with the email module on, a queued
broadcast ``EmailLog`` (prepared through the shared outbox) and the SMTP transport replaced by an accepting mock. ``_deliver``
runs the whole chain (write gates, source preparation, skip reasons, timing, connection, render, send, lease-fenced save).
Its only clock rule is ``log.sent_at = timezone.now()`` on acceptance: the stamp must equal the clock instant exactly (whole
microsecond clock, no local-day rounding), 1 microsecond before and at the New York local midnight of every scenario.
Runs autocommit (``TRANSACTIONAL_CASES``): ``_deliver`` takes the migration boundary lock before its own transaction.
"""
from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def deliver(invoke, case, patch):
    from apps.integrations.models import EmailLog
    from tests.bookings.bk_d_helpers import fixture, queued, smtp
    for index, at in enumerate((case.bounds[1] - EDGE, case.bounds[1])):
        tenant, manager, sender, resource, grant, user, booking = fixture(patch, slug=f"dlv-{case.name.replace(chr(95), chr(45))}-{index}")
        campaign, delivery, log = queued(resource, sender)
        send = smtp(patch)
        freeze(patch, at)
        invoke(log)
        row = EmailLog.objects.get(pk=log.pk)
        assert send.call_count == 1 and (row.status, row.error, row.attempts) == ("sent", "", 1), (case.name, at)
        assert row.sent_at == at, (case.name, at, row.sent_at)  # the acceptance stamp is exactly the request clock


CASES = {key("integrations.dispatch_delivery", "_deliver"): callable_case(key("integrations.dispatch_delivery", "_deliver"), deliver)}
TRANSACTIONAL_CASES = frozenset(CASES)

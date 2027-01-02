"""Round 22A shard 06 (decisions 627, 760, 898): messaging probes, delivery leases and retries, sender reservation.

Every window is an ELAPSED duration (72 h identity probe, 5 minute lease, backoff seconds, 14 day sender overlap), never a tenant day, so the proof is the exact microsecond rule on persisted rows in a
New York space (``fill`` builds every required relation).

* ``correlation.claim_canonical_probe / claim_probe``  a probe is ``expired`` once ``probe_started_at <= now - 72 h`` (inclusive)
* ``correlation.confirm_canonical_probe / confirm_probe``  ``confirmed_at`` is the clock (kept when already set)
* ``notification_delivery_claim.claim``  a leg is claimed when ``next_attempt_at <= now`` (inclusive) for ``now + 5 min``; a lapsed lease of an addressed channel is held
* ``notification_delivery.record_result``  a retry is re-armed ``retry_after`` seconds after the clock; an accepted leg stamps ``accepted_at`` with the clock
* ``notification_addressed.prepare_whatsapp``  a waiting identity probe retries ``5 min`` after the clock
* ``messaging.worker.complete``          a retry is re-armed ``60 * 2 ** (attempts - 1)`` seconds after the clock
* ``senders.reserve_sender``             a retired sender stays reserved while ``retired_at > now - 14 d`` (strict)
* ``settings_service.validate_platform_sms``  a retired tenant sender still blocks the platform number while ``retired_at >= now - 14 d`` (inclusive)
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key

HOURS72, FIVE = timedelta(hours=72), timedelta(minutes=5)


def _k(module, name):
    return key(module, name)


def _leg(world, **extra):
    from apps.integrations.models_contract import NotificationDelivery, NotificationEnvelope
    envelope = fill(NotificationEnvelope, world.ctx, makerspace=world.space, recipient=world.member, feature="census", event="e", audience="member", source_kind="census",
                    dedup_key="r22a-" + uuid4().hex, processed_at=None)
    values = dict(makerspace=world.space, envelope=envelope, channel="whatsapp", target_key="r22a-" + uuid4().hex[:20], provider="meta", sender_key="r22a-" + uuid4().hex[:12],
                  recipient_phone_hash="h" + uuid4().hex[:20])
    values.update(extra)
    return fill(NotificationDelivery, world.ctx, **values)


def _legacy(world, **extra):
    from apps.integrations.models_messaging_delivery import MessagingDelivery
    values = dict(makerspace=world.space, user=world.member, channel="whatsapp", audience="member", feature="census", event="e", event_key="r22a-" + uuid4().hex,
                  sender_key="r22a-" + uuid4().hex[:12], recipient_phone_hash="h" + uuid4().hex[:20])
    values.update(extra)
    return fill(MessagingDelivery, world.ctx, **values)


def _correlation(delivery, started, field, **extra):
    from apps.integrations.models_messaging_consent import MessagingRecipientCorrelation
    return MessagingRecipientCorrelation.objects.create(channel="whatsapp", sender_key=delivery.sender_key, phone_hash=delivery.recipient_phone_hash,
                                                        probe_started_at=started, **{field: delivery}, **extra)


def probe_expiry(maker, field):
    def run(invoke, case, patch):
        end = case.bounds[1]
        world = mk_world(case)
        if field == "probe_notification_delivery":
            freeze(patch, end - HOURS72)
            first = maker(world, state="retrying", retryable=True)
            correlation = _correlation(first, end - HOURS72, field)
            freeze(patch, end - FIVE)
            delivery = maker(world, sender_key=first.sender_key, recipient_phone_hash=first.recipient_phone_hash,
                             state="retrying", retryable=True, last_error="identity_unconfirmed")
            for at, expected in ((end - EDGE, "wait"), (end, "expired"), (end + EDGE, "expired")):
                freeze(patch, at)
                assert invoke(delivery) == expected, (case.name, at)
                assert invoke(first) == "ambiguous", (case.name, at)
                correlation.refresh_from_db()
                assert (correlation.probe_notification_delivery_id, correlation.probe_started_at) == (
                    first.pk, end - HOURS72)
            return
        first = maker(world)
        _correlation(first, end - HOURS72, field)
        for at, expired in zip((end - EDGE, end, end + EDGE), (False, True, True), strict=True):
            freeze(patch, at)
            got = invoke(first, first.recipient_phone_hash)
            assert (got == "expired") is expired, (case.name, at, got)  # inclusive: exactly 72 h old is expired
    return run


def probe_confirmed(maker, field):
    def run(invoke, case, patch):
        from apps.integrations.models_messaging_consent import MessagingRecipientCorrelation
        end = case.bounds[1]
        world = mk_world(case)
        delivery = maker(world)
        row = _correlation(delivery, end - HOURS72, field)
        freeze(patch, end)
        invoke(delivery, phone_hash=delivery.recipient_phone_hash)
        row = MessagingRecipientCorrelation.objects.get(pk=row.pk)
        assert (row.state, row.confirmed_at) == ("confirmed", end), case.name  # stored as the clock, never recomputed
        freeze(patch, end + EDGE)
        invoke(delivery, phone_hash=delivery.recipient_phone_hash)
        assert MessagingRecipientCorrelation.objects.get(pk=row.pk).confirmed_at == end, case.name  # the first confirmation is kept
    return run


def claim_leg(invoke, case, patch):
    end = case.bounds[1]
    for at, claimed in zip((end - EDGE, end, end + EDGE), (False, True, True), strict=True):
        world = mk_world(case)
        leg = _leg(world, channel="slack", provider="slack", state="retrying", retryable=True, next_attempt_at=end)
        freeze(patch, at)
        row = invoke(leg.pk)
        assert (row is not None) is claimed, (case.name, at)
        if claimed:
            assert (row.claim_until, row.attempt_count) == (at + FIVE, 1), case.name  # a 5 minute lease, elapsed
    for at, held in zip((end - EDGE, end, end + EDGE), (False, True, True), strict=True):
        leg = _leg(mk_world(case), channel="sms", provider="twilio", state="retrying", retryable=True, claim_until=end)
        freeze(patch, at)
        assert invoke(leg.pk) is None, (case.name, at)
        leg.refresh_from_db()
        assert (leg.state == "held") is held, (case.name, at)  # a lapsed lease on an addressed channel is held, never re-sent


def record_result(invoke, case, patch):
    end = case.bounds[1]
    freeze(patch, end)
    retry = NS(error_code="timeout", accepted=False, ambiguous=False, retryable=True, retry_after=600, provider_id="", message="x")
    leg = _leg(mk_world(case), channel="slack", provider="slack", state="retrying", retryable=True, attempt_count=1, claim_until=end + FIVE)
    assert invoke(leg, retry).next_attempt_at == end + timedelta(seconds=600), case.name  # max(retry_after, backoff) seconds, elapsed
    accepted = NS(error_code="", accepted=True, ambiguous=False, retryable=False, retry_after=0, provider_id="r22a-" + uuid4().hex[:8], message="")
    leg = _leg(mk_world(case), channel="slack", provider="slack", state="retrying", retryable=True, attempt_count=1, claim_until=end + FIVE)
    assert invoke(leg, accepted).accepted_at == end, case.name


def prepare_whatsapp(invoke, case, patch):
    end = case.bounds[1]
    world = mk_world(case)
    other = _leg(world)
    leg = _leg(world, sender_key=other.sender_key, recipient_phone_hash=other.recipient_phone_hash, state="retrying", attempt_count=1, claim_until=end + FIVE)
    _correlation(other, end - timedelta(hours=1), "probe_notification_delivery")
    freeze(patch, end)
    assert invoke(leg) is False, case.name
    leg.refresh_from_db()
    assert (leg.state, leg.next_attempt_at, leg.attempt_count) == ("retrying", end + FIVE, 0), case.name  # wait 5 minutes, elapsed


def worker_complete(invoke, case, patch):
    from apps.integrations.models_messaging_delivery import MessagingDelivery
    end = case.bounds[1]
    freeze(patch, end)
    for attempts in (1, 3):
        world = mk_world(case)
        token = uuid4()
        row = _legacy(world, channel="sms", provider="twilio", status="sending", attempts=attempts, max_attempts=9, lease_token=token, lease_until=end + FIVE)
        result = NS(message_id="", ambiguous=False, retryable=True, error_code="timeout")
        assert invoke(row.pk, token, NS(channel="sms", provider="twilio", sender_key=row.sender_key), result) is True, case.name
        row = MessagingDelivery.objects.get(pk=row.pk)
        assert row.next_attempt_at == end + timedelta(seconds=60 * 2 ** (attempts - 1)), (case.name, attempts)  # elapsed backoff
        assert row.lease_token is None, case.name


def _identity(world, retired, **extra):
    from apps.integrations.models_messaging_settings import MessagingSenderIdentity
    return MessagingSenderIdentity.objects.create(sender_key="sms:AC" + uuid4().hex[:8] + ":+1555" + str(uuid4().int % 10 ** 7), channel="sms", owner="makerspace",
                                                  makerspace=world.space, tenant_reference=world.space.pk, active=False, retired_at=retired, **extra)


def reserve(invoke, case, patch):
    from apps.integrations.messaging.senders import SenderInUse
    end = case.bounds[1]
    for at, reserved in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        world = mk_world(case)
        identity = _identity(world, end - timedelta(days=14))
        freeze(patch, at)
        taker = mk_world(case).space
        if reserved:
            with pytest.raises(SenderInUse):
                invoke(sender_key=identity.sender_key, channel="sms", owner="makerspace", makerspace=taker)
        else:
            assert invoke(sender_key=identity.sender_key, channel="sms", owner="makerspace", makerspace=taker).makerspace_id == taker.pk, (case.name, at)


def validate_sms(invoke, case, patch):
    from rest_framework.exceptions import ValidationError
    end = case.bounds[1]
    for at, blocked in zip((end - EDGE, end, end + EDGE), (True, True, False), strict=True):
        identity = _identity(mk_world(case), end - timedelta(days=14))
        _, sid, number = identity.sender_key.split(":", 2)
        freeze(patch, at)
        row = NS(notifications_from_number="", from_number="+19990000000", account_sid=sid)
        if blocked:
            with pytest.raises(ValidationError):
                invoke(row)  # inclusive: exactly 14 days after retirement the sender is still reserved
        else:
            invoke(row)


def _case(module, name, run):
    return _k(module, name), callable_case(_k(module, name), run)


_C = "integrations.messaging.correlation"
CASES = dict((
    _case(_C, "claim_canonical_probe", probe_expiry(_leg, "probe_notification_delivery")),
    _case(_C, "claim_probe", probe_expiry(_legacy, "probe_delivery")),
    _case(_C, "confirm_canonical_probe", probe_confirmed(_leg, "probe_notification_delivery")),
    _case(_C, "confirm_probe", probe_confirmed(_legacy, "probe_delivery")),
    _case("integrations.notification_delivery_claim", "claim", claim_leg),
    _case("integrations.notification_delivery_result", "record_result", record_result),
    _case("integrations.notification_addressed", "prepare_whatsapp", prepare_whatsapp),
    _case("integrations.messaging.worker", "complete", worker_complete),
    _case("integrations.messaging.senders", "reserve_sender", reserve),
    _case("integrations.messaging.settings_service", "validate_platform_sms", validate_sms),
))
DATABASE_CASES = set(CASES)


# The registry no longer counts this function; its proof is kept and still runs
# (test_moved_time_rules_de_census_D04).
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/integrations/notification_delivery_result.py::record_result",  # also a registry case in round11_r40e_04
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)

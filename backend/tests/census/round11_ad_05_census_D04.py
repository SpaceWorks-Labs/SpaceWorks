"""Round 11, lane ``ad``, shape 4 (decision 760): elapsed-time arithmetic with an injected ``now`` (no database).

Every window here is elapsed seconds/minutes added to an absolute instant (booking lead, the signed-request skew,
the embed TTL, the staff idle cut-off), so the boundary is one tick and a DST change inside the span moves nothing.
The one exception is the booking advance horizon, which counts CALENDAR days in the space zone (decision 1045, as 627/1027). ``now`` is injected at the exact edge and one tick either side; expected values are
literals built from UTC ``timedelta`` arithmetic.
"""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from rest_framework.exceptions import ValidationError

from tests.census.ad_common_census_D04 import DAY, register
from tests.census.scenarios_census_D04 import EDGE

HOUR = timedelta(hours=1)
NY = ZoneInfo("America/New_York")


def booking_rules(case, patch):
    from apps.bookings import services_schedule

    patch.setattr(services_schedule, "enforce_opening_hours", lambda space, starts_at, ends_at: None)
    now = case.now
    space = NS(makerspace=NS(timezone="America/New_York"), min_booking_duration_minutes=15, max_booking_duration_minutes=600,
               booking_lead_time_minutes=60, max_booking_advance_days=30)
    horizon = (now.astimezone(NY).replace(tzinfo=None) + 30 * DAY).replace(tzinfo=NY)  # 30 LOCAL days, independent oracle
    for starts, want in ((now + HOUR, None), (now + HOUR - EDGE, ValidationError),  # lead edge: inclusive
                         (horizon, None), (horizon + EDGE, ValidationError)):  # 30 calendar days in the space zone
        yield (space, starts, starts + HOUR, now), {}, want, None
    crossing = datetime(2024, 3, 1, 17, 0, tzinfo=UTC)  # 12:00 EST; the horizon 30 local days on is 12:00 EDT = 16:00Z, an elapsed hour early
    last = datetime(2024, 3, 31, 16, 0, tzinfo=UTC)
    yield (space, last, last + HOUR, crossing), {}, None, None
    yield (space, last + EDGE, last + HOUR, crossing), {}, ValidationError, None
    yield (space, now + 2 * HOUR, now + 2 * HOUR + timedelta(minutes=15), now), {}, None, None  # min length edge
    yield (space, now + 2 * HOUR, now + 2 * HOUR + timedelta(minutes=15) - EDGE, now), {}, ValidationError, None
    yield (space, now + 2 * HOUR, now + 2 * HOUR + timedelta(minutes=600), now), {}, None, None  # max length edge
    yield (space, now + 2 * HOUR, now + 2 * HOUR + timedelta(minutes=600) + EDGE, now), {}, ValidationError, None


def signed_request(case, patch):
    from apps.card_designs.image_adapter import signing
    from apps.card_designs.image_adapter.contract import TIMESTAMP_SKEW_SECONDS as SKEW

    stamp = int(case.now.timestamp())
    headers = signing.sign("census-secret", "POST", "/render", b"{}", timestamp=stamp, nonce="census-nonce")
    for now, want in ((stamp + SKEW, None), (stamp + SKEW + 0.5, "stale_timestamp"),
                      (stamp - SKEW, None), (stamp - SKEW - 0.5, "stale_timestamp")):
        yield ("census-secret", "POST", "/render", b"{}", headers), {"now": now}, want, None
    yield ("census-secret", "POST", "/render", b"{}", headers), {"now": stamp, "seen_nonce": lambda n: True}, \
        "replayed_nonce", None


def embed_url(case, patch):
    stamp = int(case.now.timestamp())
    for ttl in (600, 86400):
        yield ("https://bi.example", "census-secret", 7), {"now": stamp, "ttl": ttl}, case.now + timedelta(
            seconds=ttl), lambda result: result[1]


class Token(dict):
    payload = {}


def staff_until(case, patch):
    from apps.accounts import staff_identity, staff_session_policy as policy

    patch.setattr(staff_identity, "has_staff_role", lambda user, *_rest: True)
    patch.setattr(policy, "limits", lambda user: (8, 30))
    patch.setattr(policy, "_is_device", lambda token: False)
    now = int(case.now.timestamp())
    for idle_from, want in ((now - 1800, now + 8 * 3600), (now - 1801, now)):  # idle strictly past 30 minutes
        token = Token({policy.AUTH_TIME: now})
        yield (NS(pk=1), token, now, idle_from), {}, None, None
        assert token[policy.STAFF_UNTIL] == want, idle_from


TABLE = (
    ("bookings.services_rules", "enforce_booking_rules", booking_rules),
    ("card_designs.image_adapter.signing", "verify", signed_request),
    ("analytics.embedding", "dashboard_url", embed_url),
    ("accounts.staff_session_policy", "_stamp", staff_until),
)
CASES = register(TABLE)

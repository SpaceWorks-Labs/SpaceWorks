"""Round 11, lane ``ad2`` (decision 760): shared persisted world builders for apps a-d.

Every shard ``round11_ad2_NN_census_D04.py`` imports its rows from here, so a domain world (sessions/tokens, bookings,
card jobs, backup/billing) is built ONCE and each function proof only names the boundary field. All builders create
real rows in the New York scenario space that ``seed_world`` pins, never a stand-in object, and every probe runs the
REAL function with the clock frozen (or injected) at ``end - 1us``, ``end`` and ``end + 1us`` of the scenario day
(the next local midnight, a different instant from the UTC midnight in all five scenarios). The generic row builder
``fill`` and ``stamp`` come from the ``mk`` lane's world so required columns are never re-derived by hand.
"""
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.ad_common_census_D04 import DAY, edges, freeze, register  # noqa: F401 (shard re-exports)
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp  # noqa: F401 (shard re-exports)
from tests.census.scenarios_census_D04 import EDGE  # noqa: F401 (shard re-exports)

ORIGIN = "https://census.example.test"


def no_cache():
    """A cache stand-in that never holds a value, so a probe never reads another probe's entry."""
    return NS(get=lambda *a, **k: None, set=lambda *a, **k: None, delete=lambda *a, **k: None)


def web_request(origin=ORIGIN, **extra):
    """The only parts of a request the auth-challenge services read: headers, cookies and META."""
    return NS(headers={"Origin": origin}, COOKIES={}, META={}, user=NS(is_authenticated=False), **extra)


def password_envelope(status, **columns):
    """One recovery envelope (one per user: the unique constraint makes ``fill`` build a fresh account each call)."""
    from apps.accounts.models import PasswordResetEnvelope

    columns.setdefault("requested_at", columns.get("claim_expires_at") or columns.get("expires_at"))
    return fill(PasswordResetEnvelope, None, status=status, **columns)


def spaced_member(case):
    """``mk_world``: the NY space, its staff actor, a member with an active term and a stranger tenant."""
    return mk_world(case)


def bookable(world, **columns):
    """One bookable room of the world's space (buffers, cut-off hours and approval mode are columns)."""
    from apps.bookings.models import BookableSpace

    return BookableSpace.objects.create(makerspace=world.space, name="Room " + uuid4().hex[:6], **columns)


def booking(room, starts_at, ends_at, status="confirmed", member=None, **columns):
    """One persisted booking; ``stamp`` moves ``calendar_updated_at`` / ``cancelled_at`` to a boundary afterwards."""
    from apps.bookings.models import Booking

    return Booking.objects.create(space=room, member=member, name="Census", email="census@example.test",
                                  starts_at=starts_at, ends_at=ends_at, status=status, **columns)


def member_membership(mk):
    """``(makerspace, user_id)`` view of the world's member, the shape the notice builders read."""
    return NS(makerspace=mk.space, user_id=mk.member.pk)

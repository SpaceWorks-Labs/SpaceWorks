"""Round 11, lane ``ad``, shape 3 (decision 760): booking / term / cache windows over plain objects (no database).

Each window is an ELAPSED offset from a stored absolute instant (cancellation cutoff hours, departure grace,
arrival lead, term end, a monotonic cache TTL), so the boundary is a single microsecond and no DST change inside
the span moves it. The clock is frozen at ``end - 1us``, ``end`` and ``end + 1us`` of the New York scenario day.
Expected values are literals; inclusive/exclusive edges are stated per entry.
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.ad_common_census_D04 import DAY, edges, freeze, register
from tests.census.round11_ad_02_census_D04 import live_at

CUTOFF_HOURS = 2


def member_cancel(case, patch):
    end = case.bounds[1]
    for status, want in (("confirmed", (True, False, False)), ("pending", (True, False, False)),
                         ("cancelled", (False, False, False))):
        booking = NS(arrived_at=None, status=status, starts_at=end + timedelta(hours=CUTOFF_HOURS),
                     space=NS(cancellation_cutoff_hours=CUTOFF_HOURS))
        yield from live_at(case, patch, lambda at, booking=booking: (NS(context={}), booking), want)
    arrived = NS(arrived_at=case.now, status="confirmed", starts_at=end + timedelta(hours=CUTOFF_HOURS),
                 space=NS(cancellation_cutoff_hours=CUTOFF_HOURS))
    yield from live_at(case, patch, lambda at: (NS(context={}), arrived), (False,) * 3)


def member_checkout(case, patch):
    from datetime import timedelta
    from apps.bookings.services_departure import MEMBER_GRACE_AFTER_END
    assert MEMBER_GRACE_AFTER_END == timedelta(days=2)  # the length itself: a changed number fails
    from apps.bookings.services_departure import MEMBER_GRACE_AFTER_END

    end = case.bounds[1]
    booking = NS(departed_at=None, status="confirmed", starts_at=end - 3 * DAY, ends_at=end - MEMBER_GRACE_AFTER_END)
    yield from live_at(case, patch, lambda at: (NS(context={}), booking), (True, True, False))  # inclusive end
    done = NS(departed_at=case.now, status="confirmed", starts_at=end - 3 * DAY, ends_at=end)
    yield from live_at(case, patch, lambda at: (NS(context={}), done), (False,) * 3)


def staff_depart(case, patch):
    from datetime import timedelta
    from apps.bookings.services_departure import EARLIEST_BEFORE_START
    assert EARLIEST_BEFORE_START == timedelta(minutes=30)  # the length itself: a changed number fails
    from apps.bookings.services_departure import EARLIEST_BEFORE_START

    end = case.bounds[1]
    booking = NS(departed_at=None, status="confirmed", starts_at=end + EARLIEST_BEFORE_START, ends_at=end + DAY)
    yield from live_at(case, patch, lambda at: (booking,), (False, True, True))  # not before the lead window opens


def term_standing(case, patch):
    from apps.makerspaces import membership_term_history as history
    from apps.makerspaces.models_membership_rules import TermStanding
    from apps.makerspaces.models_membership_terms import MembershipTerm

    patch.setattr(history, "grace_end", lambda term: term.ends_at)
    start, end = case.bounds
    term = NS(status=MembershipTerm.Status.ACTIVE, starts_at=start, ends_at=end)
    yield from live_at(case, patch, lambda at: (NS(), term), (TermStanding.ACTIVE, TermStanding.LAPSED,
                                                               TermStanding.LAPSED))
    upcoming = NS(status=MembershipTerm.Status.ACTIVE, starts_at=end, ends_at=end + DAY)
    yield from live_at(case, patch, lambda at: (NS(), upcoming), (TermStanding.UPCOMING, TermStanding.ACTIVE,
                                                                  TermStanding.ACTIVE))


def mac_key_cache(case, patch):
    from apps.audit import keys

    entry = keys._CacheEntry(100.0, b"census-key")
    for tick, want in ((99.999999, b"census-key"), (100.0, None), (100.000001, None)):
        cache = keys.AuditMacKeyCache()
        cache._entries[7] = entry
        patch.setattr(keys, "monotonic", lambda tick=tick: tick)
        yield (cache, 7), {}, want, None
        assert (7 in cache._entries) is (want is not None)  # an expired entry is evicted, a live one stays


TABLE = (
    ("bookings.serializers_member", "MemberBookingSerializer.get_can_cancel", member_cancel),
    ("bookings.serializers_member", "MemberBookingSerializer.get_can_checkout", member_checkout),
    ("bookings.arrival_projection", "_can_depart", staff_depart),
    ("admin_api.serializers_membership_plans", "MembershipTermSerializer.get_standing", term_standing),
    ("audit.keys", "AuditMacKeyCache.get", mac_key_cache),
)
CASES = register(TABLE)

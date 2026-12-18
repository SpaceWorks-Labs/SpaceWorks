"""D07 inventory lane A, part 4: reviewed member/public-route answer pairs for a foreign vs a missing makerspace slug (decision 1081, item 2).

A public makerspace's existence is not secret: `get_public_makerspace` (apps/makerspaces/lookup.py:7-22) resolves ANY servable
space by slug. A member/public route therefore answers a foreign PUBLIC slug from that space's own scope (an empty own-bookings
list, or a 404 naming the missing object inside it) and a MISSING slug with the plain 404 `Not found.`. The pair per route is
recorded here, each with the source that decides it. The probe (`test_inv_lane_a_05_D07`) also proves the other half of the
decision: a foreign space that is NOT public (suspended) answers exactly like a missing one.

Importing this module never touches the database.
"""
LOOKUP = "apps/makerspaces/lookup.py:7"
NOT_FOUND = (404, "not_found")
# (url name, method, answer for a foreign PUBLIC slug, source deciding it)
ORACLE_ROWS = (
    ("member-booking-list", "GET", (200, None), "apps/bookings/views_member.py:36 own_bookings: resolves the slug through get_public_makerspace, lists the caller's own rows there"),
    ("member-booking-feed-settings", "GET", (200, None), "apps/bookings/views_feed.py:77-80 BookingFeedSettingsView.get: the caller's own feed state in the resolved space"),
    ("member-booking-feed-settings", "DELETE", (204, None), "apps/bookings/views_feed.py:115-129 BookingFeedSettingsView.delete: idempotent revoke of the caller's own feed"),
    ("member-booking-calendar", "GET", NOT_FOUND, "apps/bookings/views_member.py:44 own_booking: get_object_or_404 of the caller's booking inside the resolved space (`No Booking matches`)"),
    ("member-booking-cancel", "POST", NOT_FOUND, "apps/bookings/views_member.py:44 own_booking: get_object_or_404 of the caller's booking inside the resolved space"),
    ("member-booking-confirmation", "GET", NOT_FOUND, "apps/bookings/views_member.py:44 own_booking: get_object_or_404 of the caller's booking inside the resolved space"),
    ("member-booking-confirmation-png", "GET", NOT_FOUND, "apps/bookings/views_member.py:44 own_booking: get_object_or_404 of the caller's booking inside the resolved space"),
    ("member-booking-pass", "GET", NOT_FOUND, "apps/bookings/views_member.py:44 own_booking: get_object_or_404 of the caller's booking inside the resolved space"),
    ("member-booking-rotate-checkin", "POST", NOT_FOUND, "apps/bookings/views_member.py:44 own_booking: get_object_or_404 of the caller's booking inside the resolved space"),
    ("public-event-venue", "GET", NOT_FOUND, "apps/bookings/views_venue.py:102-104: get_object_or_404 of the event inside the resolved space (`No Event matches`)"),
    ("public-inventory", "GET", (200, None), "apps/inventory/views.py:110-111 PublicInventoryListView.get_queryset: the resolved space's public catalogue"),
    ("public-makerspace-availability", "GET", (200, None),
     "apps/space_controls/views_announcements.py:156-160 PublicAvailabilityView.get: a SUSPENDED space answers 200 `paused` and an "
     "archived or moved one 200 `archived`/`moved` on purpose (decision 1100; apps/space_controls/public_state.py public_state); "
     "only an unknown slug, a never-live space or an archived space hidden from the directory is 404"),
    ("v1:public-inventory", "GET", (200, None), "apps/inventory/views.py:110-111 PublicInventoryListView.get_queryset: the resolved space's public catalogue"),
)
SLOT = "makerspace_slug"
PAUSED_VISIBLE = frozenset({"public-makerspace-availability"})  # by design: the public availability page tells that a space is paused
SLOT_ORACLE_OVERRIDES = {}  # filled lazily by `overrides()`: operation keys need the URL resolver


def overrides():
    """{(operation key, selector): {"foreign": (status, code), "missing": (404, "not_found"), "source": "file:line"}}."""
    from tests.census.inventory_census_D07 import operations
    by_name = {(op.bare_name, op.method): op for op in operations()}
    return {(by_name[(name, method)].key, SLOT): {"foreign": foreign, "missing": NOT_FOUND, "source": LOOKUP + "; " + source,
                                                  "hidden": foreign if name in PAUSED_VISIBLE else None}
            for name, method, foreign, source in ORACLE_ROWS if (name, method) in by_name}

"""A restore deletes ranked tables in the repository lock order, so a delete never climbs back up it."""

from apps.backup.space_restore_graph import in_lock_order


def test_events_and_rooms_are_deleted_before_bookings():
    labels = ("bookings.Booking", "audit.AuditLog", "events.Event", "bookings.BookableSpace")
    assert in_lock_order(labels) == ["events.Event", "audit.AuditLog", "bookings.BookableSpace", "bookings.Booking"]
    assert in_lock_order(("audit.AuditLog",)) == ["audit.AuditLog"]

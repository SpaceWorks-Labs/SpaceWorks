"""Whom a notice's text was written for: the person it reaches as themselves, or staff doing their work.

``audience`` says who may be reached. A door helper or room manager without a staff role is reached as a "member",
but reads the staff text, which can name the visitor. The answer is stored on the envelope and on the inbox row, and a
person's own file copies only text written for them (decision 2216).
"""

RECIPIENT, STAFF = "recipient", "staff"
CHOICES = [(RECIPIENT, RECIPIENT), (STAFF, STAFF)]
OWN_AUDIENCES = frozenset({"requester", "member", "owner", "user", "applicant"})
#: ``(source kind, audience)`` whose text is staff text although the audience is the person's own. Every module
#: constant ``GRANT_SOURCE`` belongs here; tests/integrations/test_notification_written_for.py checks it.
STAFF_TEXT = frozenset({
    ("bookings.grant_alert", "member"),
    ("bookings.outcome", "member"),
    ("events.approval_digest", "member"),
    ("events.grant_staff", "member"),
    ("events.linked_booking_change_grant", "member"),
    ("events.linked_booking_notice_grant", "member"),
    ("events.linked_venue_outage_grant", "member"),
    ("maintenance.work_order", "requester"),
    ("operations.attention", "member"),
})
#: Categories of the kinds above: an older inbox row holds no source kind, so there it stays in doubt.
MIXED_FEATURES = frozenset({"api_access", "bookings", "events", "maintenance"})


def written_for(audience, source_kind):
    return RECIPIENT if audience in OWN_AUDIENCES and (source_kind, audience) not in STAFF_TEXT else STAFF


def own_envelope_text(envelope):
    """True when the text was surely written for the recipient. Rows from before the column go by a known source."""
    from .notification_sources import SOURCES
    if envelope.written_for:
        return envelope.written_for == RECIPIENT
    return envelope.source_kind in SOURCES and written_for(envelope.audience, envelope.source_kind) == RECIPIENT


def own_inbox_text(row):
    if row.written_for:
        return row.written_for == RECIPIENT
    return row.audience == "member" and row.feature not in MIXED_FEATURES

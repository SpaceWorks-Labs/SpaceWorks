"""Shared values for event submissions, calendars and credentials."""

# These submission states can furnish evidence and participate in the shortlist.
ELIGIBLE_SUBMISSION_STATUSES = ("submitted", "locked", "under_review", "judged")
SUBMISSION_TRIAGE_STATUSES = ("pending", "eligible", "ineligible", "hidden")
PEOPLES_CHOICE_AUDIENCES = (("members", "Any signed-in member"), ("attendees", "Checked-in attendees only"))
# Cap each source independently so one busy calendar cannot crowd out the others.
CALENDAR_FEED_SOURCE_LIMIT = 500
# Cleanup owns these states, including the recoverable expiring and deleting phases.
SUBMISSION_ASSET_RETIREMENT_STATES = {"aborted", "rejected", "quarantined", "expiring", "expired", "deleting"}
BADGE_FIELD_VALUE_MAX_LENGTH = 120
EVENT_CERTIFICATE_STOCKS = {
    "a6-portrait": (105, 148),
    "4x6": (101.6, 152.4),
    "3x4": (76.2, 101.6),
    "4x3": (101.6, 76.2),
    "cr80-portrait": (53.98, 85.6),
    "cr80-landscape": (85.6, 53.98),
}
EVENT_PROGRAMME_CONTRACT_VERSION = 3

SUBMISSION_STATUSES = ("draft", *ELIGIBLE_SUBMISSION_STATUSES, "disqualified", "withdrawn")

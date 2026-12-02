"""Parity O-B2: asking an applicant for changes, and bulk actions on the member register. States, round numbers and
counts only: never the staff note to the applicant, an answer, a phone number, a state or a photo key."""

from django.utils.translation import gettext_noop
from .presentation_catalog_types import P

ENTRIES = (
    P("membership.changes_requested", gettext_noop("Applicant asked for changes"), ("from_state", "to_state", "round")),
    P("membership.request_resubmitted", gettext_noop("Applicant resubmitted their request"),
      ("from_state", "to_state", "round")),
    P("membership.register_bulk_applied", gettext_noop("Bulk action applied from the member register"),
      ("bulk_action", "rows", "applied", "refused")),
    # FEAT-RENEWAL: a change to a member's form answers shows WHICH fields changed (question ids and
    # join_fields.<name>), never a value.
    P("membership.answers_changed", gettext_noop("Member's form answers changed"), ()),
    P("membership.renewal_held", gettext_noop("Renewal held for approval or re-confirmation"),
      ("membership_id", "term_id", "reason")),
    P("membership.renewal_approved", gettext_noop("Renewal approved"), ("membership_id", "term_id")),
    P("membership.renewal_reconfirmed", gettext_noop("Member re-confirmed details for renewal"),
      ("membership_id", "term_id", "answers", "photo")),
    P("membership.renewed_into_plan", gettext_noop("Renewed into another plan"),
      ("membership_id", "term_id", "from_plan_id", "to_plan_id")),
    P("membership.join_fields_applied", gettext_noop("Join form details applied to the member"), ("fields",)),
)

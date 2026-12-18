"""Decision 975 (join package, lane A): request-first, automatic approval and Hold. States, ids, dates and condition
KEYS only: never a form answer, the staff hold note, a contact detail or a smart-group definition."""

from django.utils.translation import gettext_noop
from .presentation_catalog_types import P

ENTRIES = (
    P("membership.request_accepted", gettext_noop("Join request accepted, form due"),
      ("from_state", "to_state", "form_due_at", "auto", "passed")),
    P("membership.form_completed", gettext_noop("Applicant completed the membership form"),
      ("from_state", "to_state")),
    P("membership.form_reminder_sent", gettext_noop("Membership form reminder sent"), ("form_due_at",)),
    P("membership.auto_approval_checked", gettext_noop("Automatic approval conditions checked"), ()),
    P("membership.application_auto_approved", gettext_noop("Application approved automatically"),
      ("passed", "order")),
    P("membership.request_held", gettext_noop("Join request put on hold"), ("from_state", "to_state", "until")),
    P("membership.request_unheld", gettext_noop("Join request resumed"), ("from_state", "to_state", "via")),
)

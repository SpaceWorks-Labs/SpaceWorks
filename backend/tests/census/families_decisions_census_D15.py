"""Audit-only BY DECISION (class ``audit_only_decision``): (id, regex over ``path::qualname``, reason, decision number).

Decision 605(c): booking arrival/departure stay audit-only; booking reversal and issue resolution notify, so only the
departure record itself is listed. Decision 608(2) (report triage ``no_issue``) is a BRANCH of the notifying
``triage_problem_report`` command, so it stays a direct-notify row proved by its parity test, not a separate writer.
"""
RULES = (
    ("booking-departure-record", r"^apps/bookings/services_departure\.py::record_departure",
     "recording a departure is audit-only; only a resolved issue notifies the booker", 605),
)

"""Routes the race cannot close a space against, because there is nothing to refuse.

Nothing here is taken on trust: `race.assert_admission` watches every statement of an exempt request and fails it on
any write, and a retired route has to give its retired answer. An exempt route that starts writing turns red.
"""

from apps.machines.retired import RetiredCertificationView

# Retired surfaces that refuse in their own code, by URL name (one write method each).
RETIRED_ROUTES = {"messaging-settings": "legacy_messaging_retired"}

# URL names whose POST answers without writing a row.
NO_WRITE = {
    "admin-booking-arrival-resolve": "reads the booking a scanned code belongs to",
    "admin-card-design-barcode": "encodes a sample symbol",
    "admin-card-design-preview": "renders the unsaved drawing",
    "admin-email-template-preview": "renders sample values",
    "admin-event-card-job-preview": "counts the sheets a print would take",
    "admin-event-check-in-resolve": "reads the registration behind a code",
    "admin-guest-pass-scan": "reads the pass behind a code",
    "admin-id-programme-card-job-preview": "counts the sheets a print would take",
    "admin-id-programme-import-preview": "reads the uploaded rows",
    "admin-member-card-job-preview": "counts the sheets a print would take",
    "admin-member-import-preview": "reads the uploaded rows",
    "inventory-import-preview": "reads the uploaded rows",
    "admin-quiz-preview": "checks a form schema",
    "admin-shelf-coverage": "reads which targets have a light",
    "admin-shop-pos-quote": "prices a basket",
    "admin-space-booking-quote": "prices a booking",
    "billing-tax-gstin": "checks a number's form",
    "billing-tax-preview": "works out tax on an amount",
    "events-programme-admin-application-stage-assignment-preview": "plans an assignment",
    "events-programme-admin-certificate-issue-plan": "plans who would get a certificate",
    "events-programme-admin-certificate-issue-sample": "renders a sample",
    "events-programme-admin-certificate-issue-values": "reads one recipient's values",
    "events-programme-admin-form-validate": "validates answers",
    "pricing-impact": "compares prices",
    "reminder-messaging-preview": "renders a reminder",
    "staff-kit-preview": "lists a kit's parts",
    "public-shop-quote": "prices a basket",
    # No row until `complete`; a moved space is refused by `assert_write_allowed` without a row lock.
    "admin-walk-in-file-presign": "signs an upload address",
}


# Legacy writers that now only refuse (400 once authorised, 403/404 before).
REFUSING_WRITERS = {f"admin-users-{name}" for name in (
    "space-managers", "inventory-managers", "machine-managers", "event-managers", "booking-managers", "handover")}

# Deliberate writes a closing space still keeps, by URL name: only the named table may be written.
# The evidence claim is taken before the workflow lock so storage is never called under it; the request must still
# be refused. A closing receipt records work that had already left the building, so it may also answer success.
EVIDENCE_CLAIM_TABLE = "evidence_evidenceuploadfinalization"
EVIDENCE_CLAIMS = {"direct-loans", "direct-loan-return", "request-issue", "request-return", "guest-admin-request-return"}
CLOSING_RECEIPTS = dict.fromkeys(
    ("admin-makerspace-email-test", "admin-makerspace-grafana-test",
     "admin-membership-join-requests-bulk-decide"), "audit_auditlog")


def retired_code(match):
    """The code a retired route answers, or None for a live one."""
    view = getattr(match.func, "view_class", None) or getattr(match.func, "cls", None)
    if view is not None and issubclass(view, RetiredCertificationView):
        return "certifications_retired"
    return RETIRED_ROUTES.get(match.url_name)

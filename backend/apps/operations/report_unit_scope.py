"""Decision 2204: what each report does for staff limited to a unit (or grouping).

Every registry key is declared exactly once, here or in the two narrowed sets of `report_member_scope`:

* members / money -- the builder narrows its rows to the viewer's people before grouping and paging;
* no_people      -- stock, machine, room and system figures: no person and no member's money in them;
* space          -- names or counts people, or totals money, for the whole space: refused.

A key declared nowhere keeps `scope_kind="none"` and is refused too, so a new report fails closed until
somebody says what it shows (the registry walk test also fails until then).
"""
from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied

from apps.makerspaces.member_unit_scope import allowed_user_ids


#: `scope_kind` values whose builders narrow; only these reach a limited reader with rows about people.
NARROWED_KINDS = frozenset({"members", "money"})
OPEN_KINDS = NARROWED_KINDS | {"no_people"}

NO_PEOPLE_REPORT_KEYS = frozenset("""
    asset-usage booking-consumables booking-lead-time booking-occupancy booking-resource-utilization
    booking-resource-utilization-pdf booking-utilization consumable-pools consumable-usage damaged-lost
    damaged-missing device-adapter-activity device-health event-consumables evidence-compliance import-quality
    inventory-control inventory-utilisation inventory-utilisation-by-category inventory-valuation
    inventory-watch-demand loan-throughput machine-consumables machine-downtime machine-errors machine-jobs
    machine-service machine-session-busiest machine-session-idle machine-session-utilisation machine-usage
    machine-usage-heatmap machine-use-by-event maintenance-activity module-operational-health most-lent
    printer-jobs problem-reports procurement-performance qr-scans recently-added repairs-parts-used
    repairs-time-by-area repairs-work-orders report-usage request-funnel service-queue-times shop-stock-value
    stock-health stock-transfers stocktake-variance summary taken-items warranty-expiry
""".split())

SPACE_ONLY_REPORT_KEYS = frozenset("""
    audit-activity audit-activity-hours audit-top-actors audit-trail booking-answers booking-equipment
    booking-loan-timeline booking-reservations card-studio-activity certification-coverage channel-usage
    documents-register donations-campaign-progress donations-pledges donations-sponsor-perks event-attendance
    event-attendance-pdf event-certificates-issued event-checkin-times event-equipment event-feedback
    event-feedback-scores event-finance event-funnel event-loan-timeline event-orders event-registrations
    event-revenue event-signups fablab-health finance-bookings finance-donations finance-events
    finance-inventory finance-machines finance-shop gstr1 gstr3b income-spending incidents-register
    loan-purpose-summary machine-access-grants mobile-auth mobile-devices organization-membership
    platform-channel-usage platform-profile-adoption platform-services platform-usage printer-service
    prizes-owed repairs-technician-workload shop-product-sales shop-sales staff-roster-export tax-summary
""".split())


def declared_kind(key, fallback):
    if key in NO_PEOPLE_REPORT_KEYS:
        return "no_people"
    return "space" if key in SPACE_ONLY_REPORT_KEYS else fallback


def refusal_reason(actor, definition, makerspace_id):
    """Why this reader may not have the report, or None.

    No actor is trusted internal work; a deployment-wide run has no one space whose limit could apply.
    """
    if actor is None or makerspace_id is None or definition.scope_kind in OPEN_KINDS:
        return None
    if allowed_user_ids(actor, makerspace_id, definition.required_action) is None:
        return None
    return gettext("This report covers the whole space, and your role is limited to one unit.")


def require_report_unit_scope(actor, definition, makerspace_id):
    """403 `unit_scope_forbids` when a limited reader asks for a report that cannot be narrowed."""
    reason = refusal_reason(actor, definition, makerspace_id)
    if reason:
        error = PermissionDenied(reason)
        error.detail = {"code": "unit_scope_forbids", "detail": reason}
        raise error

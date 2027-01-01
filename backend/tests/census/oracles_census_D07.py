"""Exact transport/protocol oracles, with their decided or executable contracts."""
from tests.census.adapters.d07_payout_native import PAYOUT_WRITES


# These are restricted-account probe dispositions, not whole-operation exemptions.
# Claim redemption has no bearer authentication; it must get its own code fixture.
RESTRICTED_PROBE_EXEMPTIONS = {
    "auth-claim-redeem": "views_claim.ClaimRedemptionView authenticates a claim code, not a bearer account.",
    "auth-walk-in-contact-confirm": "views_walk_in_contact authenticates the mailed link alone (authentication_classes=[]).",
    "payment-document-download": "Decision 260/restricted_admission admits own signed receipts; needs a signed owner grant.",
}


def early_answer(op):
    from apps.machines.retired import RetiredCertificationView
    from apps.managed_hosting.views_platform import _Platform, InvoiceListCreateView
    from apps.managed_hosting.availability import plans_enabled

    if op.cls is not None and issubclass(op.cls, RetiredCertificationView):
        # Decision 319 addendum, machines/retired.py: before authentication.
        return 410, "certifications_retired"
    if op.cls is not None and issubclass(op.cls, (_Platform, InvoiceListCreateView)) and not plans_enabled():
        # managed_hosting/views_platform.py:_Platform.initial gates first.
        return 404, "not_found"
    return None


# Payee-money operations require a full session (219d/224c/226g). Probe with valid local
# bindings and input, since a lookup or serializer can run before the full-session check.
SESSION_ONLY_READS = frozenset({
    ("events-programme-admin-prize-payouts", "GET"), ("events-programme-admin-prize-claims", "GET"),
    ("events-programme-admin-peoples-choice-payouts", "GET"), ("events-programme-admin-prize-pool", "GET"),
    ("events-programme-admin-prize-outcomes", "GET"),
    # 1290 sweep: full payee details and PAN require an interactive session even on a POST read; backend/apps/events/judging/views_prize.py:85-94 and backend/apps/payments/payout_session.py:17-27
    ("events-programme-admin-prize-claim-reveal", "POST"),
    # 1290 sweep: insist on the same session-only rule when the finance detail includes payee and payout data; backend/apps/payments/payout_session.py:17-27 and backend/apps/payments/event_payouts/views_finance.py:31-42
    ("finance-event-payout-list", "GET"), ("finance-event-payout-detail", "GET"),
    # The accounting journal carries payout lines, so it is session-only too (224c/226g).
    ("finance-accounting-export", "GET"),
    # 1290 sweep: require a live interactive session on finance, retained attachments and payout commands on both mounts; backend/apps/payments/views_finance.py:147-151 and event_payouts/authority.py:17-23
    ("finance-event", "GET"),
    ("finance-event-attachment-download", "GET"),
    ("finance-event-payout-dashboard", "GET"),
    ("finance-event-payout-acknowledge-eligibility", "POST"),
    ("finance-event-payout-cancel", "POST"),
    ("finance-event-payout-hold", "POST"),
    # round 7 lane 5: the remaining finance payout commands and payee reads share authority.authorize (line 23), so a native grant is refused too
    ("finance-event-payout-record", "POST"), ("finance-event-payout-release-hold", "POST"), ("finance-event-payout-amend", "POST"),
    ("finance-event-payout-export", "POST"), ("finance-event-payout-export-download", "GET"),
    # A booking's sensitive answers share that authority too (payments.event_payouts.authority.authorize).
    ("admin-booking-private-answers", "GET"),
    ("finance-event-payee-verify", "POST"), ("finance-event-payee-request-correction", "POST"), ("finance-event-payee-reveal", "POST"),
    # 1290 sweep: require a full session before the stage-response finance role check; backend/apps/events/staged_forms/views_admin.py:142-147 and backend/apps/payments/event_payouts/authority.py:23
    ("admin-event-stage-response-finance-detail", "GET"),
}) | PAYOUT_WRITES
FULL_SESSION_REQUIRED = (403, "full_session_required")
# Targetless cross-event lists that are web-only (decisions 173/494/524): a fixed staff device cannot resolve a makerspace
# target, so a native session is refused 403 `permission_denied` whatever its role (round 14 lane D).
NATIVE_WEB_ONLY = frozenset({
    ("events-programme-admin-my-application-reviews", "GET"),
    ("admin-organized-event-list", "GET"),  # 1290 sweep: preserve the native refusal of organizer-derived authority; backend/apps/makerspaces/origin_scope_routes_mobstaff.py:52-72
})


def native_session_only(op, transport):
    """The native refusal for a valid local session-only request, or None."""
    if transport == "native" and (op.bare_name, op.method) in NATIVE_WEB_ONLY:
        return (403, "permission_denied")
    return FULL_SESSION_REQUIRED if transport == "native" and (op.bare_name, op.method) in SESSION_ONLY_READS else None


def foreign_answer(op, transport, tenant_slot=False):
    """`tenant_slot=True`: the probe changes the path/body `makerspace_id` itself (the tenancy census), so a shard-declared
    child lookup (the `pk` slot inside the authorized space, decision 1084(2)) does not apply: the tenant check answers first."""
    early = early_answer(op)
    if early:
        return early
    from apps.accounts.delegated_routes import PLATFORM_ONLY, route_class
    if route_class(op.bare_name) == PLATFORM_ONLY:
        # Platform-only admission is role-based and independent of the tenant ID.
        return 403, "permission_denied"
    from tests.census.inv_lanes_D07 import child_lookup_routes  # a shard-declared child lookup inside the authorized space
    if not tenant_slot and op.bare_name in child_lookup_routes():
        return 404, "not_found"
    if not getattr(op.cls, "authentication_classes", ()):
        # Signed maintenance feed: its invalid bearer token remains a 404.
        return 404, "not_found"
    # Decision 576 explicitly fixes the native foreign-probe oracle.
    if transport == "native" or event_id_staff_route(op):
        return 403, "permission_denied"
    return 404, "not_found"


def event_id_staff_route(op):
    """506/524/614/646: a staff route addressed by an EVENT, SERIES or REGISTRATION id (not a makerspace id) answers the uniform
    403 for a foreign and a missing event alike. 591(e): staff application routes answer 404.
    The target kind comes from the route registries (origin-scope models, programme catalogue)."""
    from apps.accounts.programme_route_catalog import BY_NAME as PROGRAMME
    from apps.accounts.reimbursement_route_catalog import BY_NAME as REIMBURSEMENT
    from apps.makerspaces.origin_scope_routes import MODEL_LOOKUPS
    from tests.census.inventory_census_D07 import PARAM
    params = {name for _converter, name in PARAM.findall(op.path)}
    if params & {"makerspace_id", "makerspace_pk"}:
        return False
    name = op.bare_name
    if name.startswith("events-programme-admin-application"):
        return False
    lookup = MODEL_LOOKUPS.get(name)
    # Decision 646: series and registration ids join the event id (surface_policy._EVENT_ADDRESSED_MODELS).
    return ((lookup is not None and lookup[0] in {"events.Event", "events.EventSeries", "events.EventRegistration"})
            or PROGRAMME.get(name, (None, None))[1] == "event"
            or REIMBURSEMENT.get(name, (None, None, None))[1] == "event")


def restricted_answer(op, state):
    early = early_answer(op)
    if early:
        return early
    from apps.maintenance.views_feed import MaintenanceFeedCalendarView
    if op.cls is MaintenanceFeedCalendarView:
        # views_feed.py:93-106 has authentication_classes=[] and resolves only
        # the signed feed token. The intentionally invalid token is a 404.
        return 404, "not_found"
    from apps.tenant_migration.views_admission_export import MigrationAPIView

    if op.cls is not None and issubclass(op.cls, MigrationAPIView):
        # MigrationAPIView.handle_exception deliberately exports protocol codes.
        return 401, "not_authenticated"
    return 401, "account_" + state


def role_answer(op, allowed):
    return early_answer(op) or ((200, None) if allowed else (403, "permission_denied"))

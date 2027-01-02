"""The one write guard for paused (suspended) and read-only spaces (#185).

``assert_space_writable`` is called from the source gate's single state check
(``tenant_migration.gate_runtime._assert_gate_state``), which every tenant write already
passes through: the HTTP gate middleware and the late DRF guard, every service's
``tenant_write``, every Celery task bound to a tenant, every fan-out sweep and email /
notification delivery. So no view, task or message needs its own patch.

* STOPPING a machine passes in every state (``machine_stops``, decision 2328), and nothing else does with it.
* SUSPENDED refuses writes except the permits below, including settlement, privacy
  retention and the superadmin's own controls.
* A space made read-only BECAUSE a hosting invoice is overdue may still open that invoice's
  online checkout (``PAYMENT_ROUTES``, decision 2212). Nothing else opens, and a space that
  is read-only for another reason, paused or archived gains nothing from it.
* READ-ONLY refuses only where enforcement is switched on: unsafe HTTP requests (except
  exports and the space controls) and scheduled sweeps that create records. Delivery of
  existing messages, expiry, retention and settlement keep running: they create nothing new.
* A person may leave, withdraw a consent, unsubscribe and delete their account in either state (``personal_rights``).
* The live platform SUPERADMIN may write in either state (#195, applying #110/#190):
  ``superadmin_bypass`` admits it and audits every such write. Everyone else is refused.
"""

from contextlib import contextmanager, nullcontext
from contextvars import ContextVar

READ_ONLY = "read_only"
SUSPENDED = "suspended"
BOTH = frozenset({READ_ONLY, SUSPENDED})
ARCHIVED_SETTLEMENT = "archived_settlement"
PAUSED_RETENTION = "paused_retention"
HOSTING_PAYMENT = "hosting_payment"
MACHINE_STOP = "machine_stop"  # space_controls.machine_stops: stopping a machine (decision 2328)

_enforce_read_only = ContextVar("space_controls_enforce_read_only", default=False)
_permits = ContextVar("space_controls_permits", default=frozenset())
_require_open = ContextVar("space_controls_require_open", default=False)

# The superadmin's own controls must work on the very space they pause.
CONTROL_ROUTES = frozenset("""
admin-space-suspend admin-space-unsuspend admin-space-read-only admin-space-read-only-lift
admin-space-schedule admin-space-schedule-cancel admin-space-archive admin-space-unarchive
admin-space-purge admin-space-transfer-ownership admin-space-plan admin-platform-space-plan-bulk
""".split())
# Money a payer already sent settles in every state (the archived-money invariant).
SETTLEMENT_ROUTES = frozenset("""
stripe-webhook razorpay-webhook managed-hosting-stripe-webhook managed-hosting-razorpay-webhook
""".split())
# Paying the hosting invoice is the only way out of payment-overdue read-only.
PAYMENT_ROUTES = frozenset({"admin-makerspace-hosting-invoice-checkout"})
# Read-only means "view and export": producing an export file or opening a PII window
# creates no domain record. Opt-outs and provider bounce receipts only PROTECT people
# (stop mail to them), so they keep working too. So do a person's requests about their own data (decision 2362): asking for,
# preparing, recording and downloading depend on the person's right, not on the space; approving an erasure stays closed.
READ_ONLY_ROUTES = frozenset("""
one-click-unsubscribe email-bounce-webhook email-provider-webhook telegram-webhook
data-export-list-create data-export-detail data-export-download-url member-subject-export-list
member-subject-export-detail member-subject-export-download member-saved-details-export-create admin-makerspace-pii-access
member-erasure-request-withdraw admin-member-data-export admin-member-data-export-download admin-member-erasure-record
admin-inventory-export to-buy-export report-export ledger-export finance-event-payout-export
report-export-job report-export-job-download report-export-job-ticket
platform-tenant-report-job platform-tenant-report-download platform-tenant-report-ticket
evidence-retention-preview
admin-card-design-export admin-card-design-badge-export member-admission-export events-programme-member-role-application-export
""".split())

SETTLEMENT_OPERATIONS = frozenset({
    "gateway_poll", "membership_admission_settlement", "account_purge", "encryption.key_job",
    "event_order_settlement",
})
# Privacy retention that also runs while the tenant is paused (decision 1621).
PAUSED_RETENTION_OPERATIONS = frozenset({
    "evidence_object_expiry", "evidence_abandoned_upload_cleanup", "expired_data_export_purge",
    # Temporary card photos and card files are promised gone after 7 days. A batch stalled past that is closed for it.
    "card_photo_batch_expiry",
    # Who worked at a shared station, and when: kept for KIOSK_OPERATOR_LEASE_RETENTION_SECONDS.
    "kiosk_operator_lease_cleanup",
})
# Sweeps that only deliver, expire, retain or reconcile what already exists.
READ_ONLY_OPERATIONS = SETTLEMENT_OPERATIONS | PAUSED_RETENTION_OPERATIONS | frozenset({
    "auto_stop", "canonical_retention", "event_approval_digest", "event_asset_work",
    "event_certificate_resume", "event_judging_notices", "event_submission_integrity",
    "free_channel_drain", "github_contributions_refresh", "inventory_stock_snapshot",
    "issue_missing_bills", "kiosk_replay_cleanup", "loan_pickup_expiry", "loan_waitlist_lapse",
    "member_push_recovery", "membership_admission_expiry", "membership_admission_release",
    "messaging_stop_consents",
    "notification_contract_outbox", "notification_escalation", "notification_legacy_inbound",
    "notification_media_cleanup", "notification_retention", "presence_expiry",
    "public_page_asset_cleanup", "rebuild_refund_cases", "report_delivery_retention", "report_export", "report_rollup",
    "subject_export_recovery",
    # Device adapters (NCA audit 0.12.0): push delivery and byte/telemetry retention create nothing new, and the
    # safety pass only powers an idle machine off or ends an over-cap session, which protects people (decision 332b).
    "devices.adapter_webhook", "devices.adapter_retention", "devices.adapter_safety",
    # Tells the wallets what a card already says (renewed, ended); a wrongly valid pass must not outlive a read-only space.
    "wallet_pass_refresh",
    # The machine-access "ends within a week" reminder delivers a notice about an existing grant.
    "machine_access_expiry",
})


@contextmanager
def permitted(kinds):
    token = _permits.set(_permits.get() | frozenset(kinds))
    try:
        yield
    finally:
        _permits.reset(token)


@contextmanager
def without_permits():
    """Ask what an ordinary request may do, inside one that holds a permit."""
    token = _permits.set(frozenset())
    try:
        yield
    finally:
        _permits.reset(token)


def machine_stop_permitted():
    return not _require_open.get() and MACHINE_STOP in _permits.get()


@contextmanager
def enforcing_read_only():
    token = _enforce_read_only.set(True)
    try:
        yield
    finally:
        _enforce_read_only.reset(token)


@contextmanager
def require_open_space():
    """Require open space controls even when the caller holds a bypass."""
    token = _require_open.set(True)
    try:
        with enforcing_read_only():
            yield
    finally:
        _require_open.reset(token)


@contextmanager
def _hosting_payment_context():
    with enforcing_read_only(), permitted({HOSTING_PAYMENT}):
        yield


def http_context(path, view_name):
    """The write context for one unsafe HTTP request (entered by the gate middleware)."""
    if view_name in SETTLEMENT_ROUTES:
        return permitted(BOTH | {ARCHIVED_SETTLEMENT})
    if view_name in CONTROL_ROUTES:
        return permitted(BOTH)
    if view_name in PAYMENT_ROUTES:
        return _hosting_payment_context()
    if view_name in READ_ONLY_ROUTES:
        return nullcontext()
    return enforcing_read_only()


def fanout_context(operation):
    """The write context for one tenant of a scheduled sweep."""
    if operation in SETTLEMENT_OPERATIONS:
        return permitted(BOTH | {ARCHIVED_SETTLEMENT})
    if operation in PAUSED_RETENTION_OPERATIONS:
        return permitted(BOTH | {PAUSED_RETENTION})
    if operation in READ_ONLY_OPERATIONS:
        return nullcontext()
    return enforcing_read_only()


def archived_settlement_permitted():
    return not _require_open.get() and ARCHIVED_SETTLEMENT in _permits.get()


def paused_cleanup_permitted():
    return not _require_open.get() and PAUSED_RETENTION in _permits.get()


def retention_makerspaces(queryset):
    """Select live and paused, non-archived tenants for privacy retention scans."""
    from apps.makerspaces.servability import public_availability_queryset

    return public_availability_queryset(queryset)


def control_context():
    """Superadmin control services and the scheduled archive/purge run under this."""
    return permitted(BOTH)


def assert_space_writable(makerspace_id):
    require_open = _require_open.get()
    permits = frozenset() if require_open else _permits.get()
    if BOTH <= permits:
        return
    from apps.makerspaces.models import Makerspace
    from .models import SpaceControlState

    row = Makerspace.objects.filter(pk=makerspace_id).values_list(
        "lifecycle_state", "control_state__read_only_at", "control_state__read_only_source",
    ).first()
    if row is None:
        return
    lifecycle_state, read_only_at, read_only_source = row
    from .errors import SpaceReadOnly, SpaceSuspended

    paying = HOSTING_PAYMENT in permits and read_only_source == SpaceControlState.ReadOnlySource.PAYMENT_OVERDUE
    if lifecycle_state == Makerspace.LifecycleState.SUSPENDED and SUSPENDED not in permits:
        restricted, refusal = SUSPENDED, SpaceSuspended
    elif read_only_at is not None and _enforce_read_only.get() and READ_ONLY not in permits and not paying:
        restricted, refusal = READ_ONLY, SpaceReadOnly
    else:
        return
    from .superadmin_bypass import allows
    if require_open or not allows(makerspace_id, restricted):
        raise refusal()

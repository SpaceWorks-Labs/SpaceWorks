"""Round 11 lane ``r5`` shard 03 (decision 760): the stored-instant family, registered from ONE table.

Every row below has the shape documented in ``round11_r5_world_census_D04``: a persisted row carries one absolute
instant and the real function asks the database whether it is live / due at ``now``. Each entry names the model, the
column, the contract (``live_gt`` / ``due_lte`` / ``due_lt``, taken from the function's own operator), the retention
``lag`` the function subtracts from now (``0`` when it compares the raw column) and how to call the function.

* retention sweeps with an ELAPSED retention (``expired_receipts`` = 30 d, ``due_points`` = 24 h / 7 d / 90 d,
  ``due_artifacts`` = 2 h pending);
* lease / retry work queues (``due_ids``, messaging ``due_filter`` and ``claim``, ``due_recordings``);
* an open-window campaign (``open_campaigns``: ``starts_at <= now < ends_at``).
"""
from datetime import timedelta
from importlib import import_module
from uuid import uuid4

from tests.census.round11_r5_world_census_D04 import ZERO, liveness, make
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)
MEDIA = "apps.devices.models_adapter_media."


def _later(column, days=100):
    return {column: lambda tenant, value: value + days * DAY}


def _earlier(column, days=1):
    return {column: lambda tenant, value: value - days * DAY}


def _slug(tenant, value):
    return "census-" + uuid4().hex[:12]


def _event_key(tenant, value):
    return "census-" + uuid4().hex


def _history(resolution, name):
    return lambda: import_module("apps.devices.services_adapter_history").windows()[name]


def _delivery_filter(invoke, tenant, at, row):
    from apps.integrations.models_messaging_delivery import MessagingDelivery

    return MessagingDelivery.objects.filter(invoke(at))


def _announcement_filter(invoke, tenant, at, row):
    from apps.space_controls.models import PlatformAnnouncement

    return PlatformAnnouncement.objects.filter(invoke(at))


DELIVERY = "apps.integrations.models_messaging_delivery.MessagingDelivery"
CLEANUP = "apps.payments.event_payouts.cleanup_models.FinanceObjectCleanup"
CAMPAIGN = "apps.payments.donations.models_donations.DonationCampaign"
POINT = MEDIA + "AdapterTelemetryPoint"

_TABLE = (
    ("payments.event_payouts.cleanup", "due_ids", (
        (make(CLEANUP, "next_attempt_at"), "due_lte", ZERO),
        (make(CLEANUP, "lease_until", **_earlier("next_attempt_at")), "due_lte", ZERO)),
     lambda invoke, t, at, row: invoke(now=at, limit=100), {"scoped": False}),
    ("payments.donations.views_public", "open_campaigns", (
        (make(CAMPAIGN, "starts_at", slug=_slug, is_active=True, is_public=True), "due_lte", ZERO),
        (make(CAMPAIGN, "ends_at", slug=_slug, is_active=True, is_public=True, **_earlier("starts_at", 2)), "live_gt", ZERO)),
     lambda invoke, t, at, row: invoke(t.space), {}),
    ("integrations.notification_retention", "expired_receipts", (
        (make("apps.integrations.models_cutover.NotificationIngress", "processed_at", state="processed",
              protection_applied=True), "due_lt", timedelta(days=30)),),
     lambda invoke, t, at, row: invoke(at, mappings_verified=True), {"scoped": False}),
    ("integrations.messaging.worker", "due_filter", (
        (make(DELIVERY, "next_attempt_at", event_key=_event_key), "due_lte", ZERO),
        (make(DELIVERY, "lease_until", event_key=_event_key, status="sending"), "due_lt", ZERO)),
     _delivery_filter, {"scoped": False}),
    ("integrations.messaging.worker", "claim", (
        (make(DELIVERY, "next_attempt_at", event_key=_event_key), "due_lte", ZERO),
        (make(DELIVERY, "lease_until", event_key=_event_key, status="sending"), "due_lt", ZERO)),
     lambda invoke, t, at, row: invoke(row.pk), {"scoped": False, "flag": True, "per_probe": True}),
    ("devices.services_adapter_artifacts", "due_artifacts", (
        (make(MEDIA + "AdapterArtifact", "expires_at"), "due_lte", ZERO),
        (make(MEDIA + "AdapterArtifact", "created_at", **_later("expires_at")), "due_lte", timedelta(hours=2))),
     lambda invoke, t, at, row: invoke(at), {"scoped": False}),
    ("devices.services_adapter_recording", "due_recordings", (
        (make("apps.devices.models_adapter_ext.AdapterWatch", "recording_expires_at", recording_key="census.mp4"),
         "due_lte", ZERO),),
     lambda invoke, t, at, row: invoke(at), {"scoped": False}),
    ("devices.services_adapter_history", "due_points", tuple(
        (make(POINT, "ts", resolution=resolution), "due_lt", _history(resolution, name))
        for resolution, name in ((0, "raw"), (60, "minute"), (900, "quarter"))),
     lambda invoke, t, at, row: invoke(at), {"scoped": False}),
)

CASES = {}
for _module, _name, _checks, _call, _options in _TABLE:
    _operation = key(_module, _name)
    CASES[_operation] = liveness(_operation, _checks, _call, **_options)
DATABASE_CASES = set(CASES)

"""Round 11 round-11 shard 02 (decision 832): device retention sweeps and the offline scan - stored-instant ``liveness`` rows.

Every row stores one absolute instant and the real sweep decides at the three probe clocks (``end - 1us``, ``end``, ``end + 1us``) whether
the row is gone / changed (``round11_r5_world``: a fresh persisted tenant per check, the New York scenario day, never the UTC date):

* ``services_adapter_history.sweep`` and ``services_adapter_retention.sweep_media``  a QUARTER telemetry point is expired when
  ``ts < now - 90 d`` (strict: the point stays AT the cutoff)
* ``services_adapter_webhook.sweep``  a delivered log row is pruned when ``created_at < now - 14 d`` (strict)
* ``services_offline._purge_auth_artifacts``  a request nonce is purged when ``expires_at < now - 1 s`` (one extra second kept) and a
  used / revoked enrollment when ``expires_at <= now`` (inclusive)
* ``services_offline._scan_tenant`` / ``scan_offline_devices``  an active device is flagged offline when
  ``last_seen_at + offline_threshold_seconds <= now`` (inclusive)
* ``printer_state.effective_printer_state``  pure: ``device_offline`` only when the silence is STRICTLY longer than the threshold, and a job
  telemetry sample still counts as fresh while its age is ``<=`` the threshold
"""
from collections import defaultdict
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import liveness, make
from tests.census.round11_r8_world_census_D04 import ZERO, effect
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)
THRESHOLD = 300


def _quarter():
    from apps.devices.services_adapter_history import windows
    return windows()["quarter"]


_POINT = make("apps.devices.models_adapter_media.AdapterTelemetryPoint", "ts", resolution=900, series="census",
              avg=1.0, min=1.0, max=1.0)
_DELIVERY = make("apps.devices.models_adapter_push.AdapterWebhookDelivery", "created_at", status="delivered")
_NONCE = make("apps.devices.models_identity.DeviceRequestNonce", "expires_at", key_version=1,
              nonce_digest=lambda tenant, value: uuid4().hex, claimed_at=lambda tenant, value: value - HOUR)
_USED = make("apps.devices.models_identity.DeviceEnrollment", "expires_at", purpose="enroll",
             used_at=lambda tenant, value: value - HOUR)
_REVOKED = make("apps.devices.models_identity.DeviceEnrollment", "expires_at", purpose="enroll",
                revoked_at=lambda tenant, value: value - HOUR)
_DEVICE = make("apps.devices.models_identity.Device", "last_seen_at", status="active", offline_since=None,
               public_key=lambda tenant, value: uuid4().hex, key_fingerprint=lambda tenant, value: uuid4().hex,
               offline_threshold_seconds=THRESHOLD)


def _wentoffline(row):
    return row.offline_since is not None


def _history(invoke, tenant, at, row):
    invoke(at, space_id=tenant.space.pk)


def _by_now(invoke, tenant, at, row):
    invoke(now=at)


def _purge(invoke, tenant, at, row):
    invoke(tenant.space, at, 100, defaultdict(int))


def _scan(invoke, tenant, at, row):
    invoke(now=at, batch_size=100)


def printer_state(invoke, case, patch):
    end = case.bounds[1]
    machine = NS(status="idle")
    for at, state in ((end - EDGE, "idle"), (end, "idle"), (end + EDGE, "device_offline")):
        device = NS(status="active", last_seen_at=end - timedelta(seconds=THRESHOLD), offline_threshold_seconds=THRESHOLD)
        assert invoke(machine, device, None, now=at) == state, (case.name, at)
    for at, running in ((end - EDGE, True), (end, True), (end + EDGE, False)):
        device = NS(status="active", last_seen_at=at, offline_threshold_seconds=THRESHOLD)
        job = NS(telemetry_at=end - timedelta(seconds=THRESHOLD), telemetry_state="running", state="awaiting")
        assert (invoke(machine, device, job, now=at) == "running") is running, (case.name, at)


def _row(module, name, checks, call):
    operation = key(f"devices.{module}", name)
    return operation, liveness(operation, checks, call, scoped=False, per_probe=True)


_SCAN_CHECK = ((_DEVICE, "due_lte", timedelta(seconds=THRESHOLD)),)
CASES = dict([
    _row("services_adapter_history", "sweep", ((_POINT, "due_lt", _quarter),), effect(_history, None)),
    _row("services_adapter_retention", "sweep_media", ((_POINT, "due_lt", _quarter),), effect(_by_now, None)),
    _row("services_adapter_webhook", "sweep", ((_DELIVERY, "due_lt", timedelta(days=14)),), effect(_by_now, None)),
    _row("services_offline", "_purge_auth_artifacts",
         ((_NONCE, "due_lt", timedelta(seconds=1)), (_USED, "due_lte", ZERO), (_REVOKED, "due_lte", ZERO)),
         effect(_purge, None)),
    _row("services_offline", "_scan_tenant", _SCAN_CHECK, effect(_purge, _wentoffline)),
    _row("services_offline", "scan_offline_devices", _SCAN_CHECK, effect(_scan, _wentoffline)),
])
_PRINTER = key("devices.printer_state", "effective_printer_state")
CASES[_PRINTER] = callable_case(_PRINTER, printer_state)
DATABASE_CASES = set(CASES) - {_PRINTER}

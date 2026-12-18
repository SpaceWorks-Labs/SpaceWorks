"""Round 13 shard 07 (decisions 832, 898): camera-recording retention and the notification-ingress recovery sweep.

Same probe clocks and tenant-per-check discipline as shard 01:

* ``services_adapter_retention.sweep_recordings`` / ``services_adapter_recording.purge_recordings``  a recording is purged once ``recording_expires_at <= now`` (inclusive);
  object deletion is replaced by a no-op (``machines.service_storage.purge_upload``), the oracle is the watch's own ``recording_purged_at`` stamp
* ``notification_ingress.recover``  an unprocessed receipt reaches ``process`` once ``next_attempt_at <= now`` (inclusive), and a retired verifier's credentials are wiped
  once ``retired_at < now - 14 ELAPSED days`` (strict: kept AT the cutoff)
"""
from datetime import timedelta
from unittest import mock
from uuid import uuid4

from tests.census.round11_r13_02_census_D04 import _swept
from tests.census.round11_r5_world_census_D04 import liveness, make
from tests.census.round11_r8_world_census_D04 import ZERO, effect
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)
_WATCH = make("apps.devices.models.AdapterWatch", "recording_expires_at", recording_key="adapter-recordings/census")
_INGRESS = make("apps.integrations.models_cutover.NotificationIngress", "next_attempt_at", state="held")
_VERSION = make("apps.integrations.models_cutover.NotificationCredentialVersion", "retired_at", credentials="sealed",
                 generation=lambda tenant, value: uuid4().int % 2_000_000_000 + 1)


def _purge(invoke, tenant, at, row):
    with mock.patch("apps.machines.service_storage.purge_upload", return_value=None):
        invoke(at)


def _purge_space(invoke, tenant, at, row):
    with mock.patch("apps.machines.service_storage.purge_upload", return_value=None):
        invoke(at, space_id=tenant.space.pk)


def _purged(row):
    return row.recording_purged_at is not None


def _wipe(invoke, tenant, at, row):
    with mock.patch("apps.integrations.notification_ingress.process", return_value=None):
        invoke()


def _wiped(row):
    return row.credentials == "" and row.wiped_at is not None


def _both(*adapters):
    def run(scenario, patch):
        for adapter in adapters:
            adapter(scenario, patch)
    return run


_R, _P, _I = "devices.services_adapter_retention", "devices.services_adapter_recording", "integrations.notification_ingress"
CASES = {
    key(_R, "sweep_recordings"): liveness(key(_R, "sweep_recordings"), ((_WATCH, "due_lte", ZERO),), effect(_purge, _purged),
                                          scoped=False, per_probe=True),
    key(_P, "purge_recordings"): liveness(key(_P, "purge_recordings"), ((_WATCH, "due_lte", ZERO),), effect(_purge_space, _purged),
                                          scoped=False, per_probe=True),
    key(_I, "recover"): _both(
        liveness(key(_I, "recover"), ((_INGRESS, "due_lte", ZERO),), _swept("apps.integrations.notification_ingress.process"),
                 scoped=False, per_probe=True),
        liveness(key(_I, "recover"), ((_VERSION, "due_lt", 14 * DAY),), effect(_wipe, _wiped), scoped=False, per_probe=True)),
}
DATABASE_CASES = set(CASES)

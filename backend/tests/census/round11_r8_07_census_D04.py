"""Round 11 round-8 shard 07 (decision 832): messaging-credential overlap window and the cloud-job staff-export queue.

* ``messaging.senders.callback_credentials`` / ``notification_sender.callback_configurations``  a RETIRED credential still
  verifies callbacks for 14 days: ``retired_at >= now - 14d``. The stored instant is ``end - 14d`` (``lag``), so the
  three probes decide ``live_gte``; a WIPED credential is never offered
* ``cloud_jobs.work_adapters.candidates('staff-export')``  a pending export job is workable while ``expires_at > now``
  (``live_gt``); a SUBJECT-fidelity export is never workable by this queue
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r8_world_census_D04 import ZERO, liveness, make
from tests.census.scenarios_census_D04 import key

OVERLAP = timedelta(days=14)
VERSION = "apps.integrations.models_cutover.NotificationCredentialVersion"
EXPORT = "apps.data_export.models.DataExportJob"


def _credential(tenant, value, **extra):
    from apps.integrations.models_messaging_settings import MessagingSenderCredential, MessagingSenderIdentity
    identity = fill(MessagingSenderIdentity, tenant.ctx, channel="sms", owner="makerspace", makerspace=tenant.space,
                    sender_key="r8:" + uuid4().hex, active=True)
    return fill(MessagingSenderCredential, tenant.ctx, identity=identity, version=1, retired_at=value, **extra)


def _wiped_credential(tenant, value):
    return _credential(tenant, value, wiped_at=value)


def _credentials(invoke, tenant, at, row):
    return invoke(channel="sms", owner="makerspace", makerspace_id=tenant.space.pk)


def _version(**extra):
    return make(VERSION, "retired_at", configuration_reference=lambda t, v: uuid4().int % 2_000_000_000 + 1,
                makerspace_reference=lambda t, v: t.space.pk, generation=1, provider="census", **extra)


def _configurations(invoke, tenant, at, row):
    return invoke(tenant.space.pk, "census", 1)


def _export(**extra):
    return make(EXPORT, "expires_at", status="pending", **extra)


def _queue(invoke, tenant, at, row):
    return invoke("staff-export")


_TABLE = (
    ("integrations.messaging.senders", "callback_credentials",
     ((_credential, "live_gte", OVERLAP), (_wiped_credential, "never", OVERLAP)), _credentials, {},),
    ("integrations.notification_sender", "callback_configurations",
     ((_version(), "live_gte", OVERLAP), (_version(wiped_at=lambda t, v: v), "never", OVERLAP)), _configurations,
     {"scoped": False, "expect": lambda row: row.configuration_reference}),
    ("operations.cloud_jobs.work_adapters", "candidates",
     ((_export(), "live_gt", ZERO), (_export(fidelity="SUBJECT"), "never", ZERO)), _queue, {"scoped": False}),
)

CASES = {}
for _module, _name, _checks, _call, _options in _TABLE:
    _operation = key(_module, _name)
    CASES[_operation] = liveness(_operation, _checks, _call, **_options)
DATABASE_CASES = set(CASES)

"""Round 32A shard 06 (decisions 627, 760, 1016): cloud quota samples, the live stream's elapsed clocks, the metrics hour and the deployment storage TTL.

* ``cloud_quotas.email_projection.email_accounts``  the day / month an account charges are the LOCAL date / month of its ``reset_timezone`` at ``now`` (flips at that zone's midnight)
* ``cloud_quotas.projection.free_usage``            a deployment sample older than 1800 elapsed seconds (strict) is ``stale``; a tenant sample is stamped ``now``
* ``cloud_quotas.storage.reserve_upload``           a usage sample older than 1800 s (strict) refuses; the reservation lasts ``ttl`` elapsed seconds; a renewal at ``expires_at`` is refused
* ``cloud_quotas.sampling.sample_storage_chunk``    receipts created at or after the sample start are replayed (inclusive); ``sampled_at`` is the finishing instant
* ``cloud_quotas.sampling._publish``                the published instant is the OLDEST account sample, else now when any account is unknown
* ``views_live._event_stream``                      the stream ends when the monotonic clock reaches ``deadline`` and beats every ``HEARTBEAT_SECONDS`` (inclusive)
* ``views_metrics._collect``                        the delivery counters cover ``created_at >= now - 1 hour`` (inclusive)
* ``deployment_projection.deployment_projection``   a retained-storage row is listed while ``verified_at >= now - verification_ttl`` (inclusive)
"""
import re
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from django.db import transaction
from django.test import override_settings
from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, stamp
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

HOUR, DAY = timedelta(hours=1), timedelta(days=1)
NY = ZoneInfo("America/New_York")
IDENTITY = "c" * 64


FREE = {"SPACEWORKS_DEPLOYMENT_PROFILE": "free", "FREE_OBJECT_CAP_BYTES": 100, "FREE_DB_CAP_BYTES": 1000, "FREE_TICK_INTERVAL_SECONDS": 60}


def free_profile(adapter):
    """Run ``adapter`` under real ``override_settings`` (a monkeypatched, newly added Django setting cannot be torn down)."""
    def run(invoke, case, patch):
        with override_settings(**FREE):
            adapter(invoke, case, patch)
    return run


def _first(day):
    return day.replace(day=1)


def email(invoke, case, patch):
    from apps.operations.models import CloudEmailBudgetAccount, CloudEmailReservation
    account = CloudEmailBudgetAccount.objects.create(key="r32a-" + uuid4().hex[:8], provider="resend", reset_timezone="America/New_York")
    rows = ((case.date, 1), (case.date + DAY, 10))  # accepted on the scenario's local day / the next one
    for day, recipients in rows:
        CloudEmailReservation.objects.create(account=account, attempt_key=uuid4().hex, provider="resend", day=day, month=_first(day),
                                             recipients=recipients, state="accepted")
    end = case.bounds[1]
    for at, today in ((end - EDGE, case.date), (end, case.date + DAY)):
        freeze(patch, at)
        found = invoke()[0]
        assert found["accepted"] == dict(rows)[today], (case.name, at, found["accepted"])
        assert found["monthly_charged"] == sum(count for day, count in rows if _first(day) == _first(today)), (case.name, at, found["monthly_charged"])


def free_usage(invoke, case, patch):
    from apps.operations.models import CloudUsageSample
    freeze(patch, case.now)
    for age, state in ((timedelta(seconds=1800), "ok"), (timedelta(seconds=1800) + EDGE, "stale")):
        CloudUsageSample.objects.filter(metric="database", scope="deployment").delete()
        fill(CloudUsageSample, {}, metric="database", scope="deployment", used=100, sampled_at=case.now - age)
        assert invoke()["database"]["state"] == state, (case.name, age)


def free_usage_tenant(invoke, case, patch):
    from tests.census.adapters.d04_world import seed_world
    world = seed_world(case.now)
    freeze(patch, case.now)
    assert invoke(world.space)["objects"]["sampled_at"] == case.now, case.name


def _free_world(patch, now):
    from apps.operations.cloud_quotas import storage
    from apps.operations.models import CloudObjectAccount
    freeze(patch, now)
    patch.setattr(storage, "identity_for", lambda *args: IDENTITY)
    patch.setattr("apps.storage_capabilities.runtime.configured_contracts", lambda: {"private": NS(identity=NS(fingerprint=IDENTITY, bucket="private"), fingerprint="cfg")})
    return CloudObjectAccount


def reserve(invoke, case, patch):
    from apps.operations.models import CloudObjectReservation
    from apps.storage_capabilities.contracts import CapabilityError
    account = _free_world(patch, case.now).objects.create(identity=IDENTITY, used=6, sampled_at=case.now - timedelta(seconds=1800), reason="")
    args = {"bucket": "private", "key": "r32a/one", "max_bytes": 4, "ttl": 300}
    digest = invoke(None, **args)
    expires = CloudObjectReservation.objects.get(pk=digest).expires_at
    assert expires == case.now + timedelta(seconds=300), (case.name, expires)  # the sample is EXACTLY 1800 s old and still counts
    type(account).objects.filter(pk=IDENTITY).update(sampled_at=case.now - timedelta(seconds=1800) - EDGE)
    with pytest.raises(CapabilityError) as stale:
        invoke(None, **{**args, "key": "r32a/two"})
    assert stale.value.code == "storage_usage_refresh_required", case.name
    type(account).objects.filter(pk=IDENTITY).update(sampled_at=case.now)
    for at, renewed in ((expires - EDGE, True), (expires, False)):
        freeze(patch, at)
        with transaction.atomic():
            if renewed:
                assert invoke(None, **args, renew=True) == digest, (case.name, at)
            else:
                with pytest.raises(CapabilityError) as refused:
                    invoke(None, **args, renew=True)
                assert refused.value.code == "storage_reservation_reconciliation_required", (case.name, at)


def sample_chunk(invoke, case, patch):
    import time
    from apps.operations.cloud_jobs.contracts import ChunkContext
    from apps.operations.cloud_quotas import sampling
    from apps.operations.models import CloudObjectAccount, CloudObjectUsageReceipt
    _free_world(patch, case.now)
    contract = NS(identity=NS(fingerprint=IDENTITY, bucket="private"), fingerprint="cfg")
    patch.setattr(sampling, "configured_contracts", lambda: {"private": contract})
    patch.setattr("apps.operations.cloud_quotas.storage_clients.binding_client", lambda *args: NS(close=lambda: None))
    patch.setattr(sampling, "usage_page", lambda *args, **kwargs: NS(bytes_observed=100, continuation=None))
    patch.setattr(sampling, "_multipart", lambda *args: (0, {}, True))
    patch.setattr(sampling, "_database_sample", lambda: None)
    context = lambda checkpoint: ChunkContext(time.monotonic() + 20, lambda: None, checkpoint, "test", 1)  # noqa: E731
    first = sampling.sample_storage_chunk(context({}))
    assert not first.complete
    started = CloudObjectAccount.objects.get(pk=IDENTITY).started_at
    assert started == case.now, (case.name, started)
    for offset, size in ((-EDGE, 7), (timedelta(0), 50), (EDGE, 3)):
        freeze(patch, started + offset)
        CloudObjectUsageReceipt.objects.create(operation_key=uuid4().hex, bucket_alias=IDENTITY, object_key_digest="b" * 64, generation="", bytes=size,
                                               operation="finalize")
    finish = case.now + HOUR
    freeze(patch, finish)
    done = sampling.sample_storage_chunk(context(first.checkpoint))
    row = CloudObjectAccount.objects.get(pk=IDENTITY)
    assert done.complete and row.used == 100 + 50 + 3 and row.sampled_at == finish, (case.name, row.used, row.sampled_at)  # the receipt one microsecond BEFORE the start is not replayed


def publish(invoke, case, patch):
    from apps.operations.cloud_quotas import sampling
    from apps.operations.models import CloudUsageSample
    account = _free_world(patch, case.now)
    patch.setattr(sampling, "configured_contracts", lambda: {"private": NS(identity=NS(fingerprint=IDENTITY))})
    account.objects.create(identity=IDENTITY, used=10, sampled_at=case.now - 5 * HOUR, reason="")
    invoke()
    sample = CloudUsageSample.objects.get(metric="objects", scope="deployment")
    assert (sample.used, sample.sampled_at) == (10, case.now - 5 * HOUR), case.name
    account.objects.filter(pk=IDENTITY).update(reason="storage_usage_unknown")
    invoke()
    sample = CloudUsageSample.objects.get(metric="objects", scope="deployment")
    assert (sample.used, sample.sampled_at) == (None, case.now), case.name


def event_stream(invoke, case, patch):
    from apps.operations import views_live
    clock = [0.0]
    closed = []
    patch.setattr(views_live, "time", NS(monotonic=lambda: clock[0]))
    patch.setattr(views_live, "HEARTBEAT_SECONDS", 5)

    class Bus:
        def get_message(self, **kwargs):
            clock[0] += 1.0
            return None

        def close(self):
            closed.append(1)
    frames = list(invoke(Bus(), 12.0))
    assert frames == ["retry: 5000\n\n", ": keep-alive\n\n", ": keep-alive\n\n"] and closed == [1], (case.name, frames)  # beats at 5 s and 10 s; 12 s ends it
    clock[0], closed[:] = 0.0, []
    assert list(invoke(Bus(), 1.0)) == ["retry: 5000\n\n"] and closed == [1]  # the clock reaches the deadline after one poll: not before it
    clock[0], closed[:] = 0.0, []
    assert list(invoke(Bus(), 0.0)) == ["retry: 5000\n\n"] and closed == [1] and clock[0] == 0.0  # deadline already reached: no poll at all


def metrics(invoke, case, patch):
    from apps.integrations.models_email import EmailLog
    from tests.census.adapters.d04_world import seed_world
    space = seed_world(case.now).space
    freeze(patch, case.now)
    since = case.now - HOUR
    for at in (since - EDGE, since, since + EDGE):
        stamp(fill(EmailLog, {}, makerspace=space, status="sent"), created_at=at)
    text = invoke()
    line = next(line for line in text.splitlines() if line.startswith("spaceworks_notification_deliveries_last_hour") and 'channel="email"' in line and 'status="sent"' in line)
    assert int(re.search(r"(\d+)$", line).group(1)) == 2, (case.name, line)


def deployment(invoke, case, patch):
    from django.conf import settings
    from apps.operations.models import StorageCapabilityState
    from apps.storage_capabilities.verification import verification_ttl
    patch.setattr(settings, "SPACEWORKS_DEPLOYMENT_MODE", "managed", raising=False)
    patch.setattr(settings, "SPACEWORKS_DEPLOYMENT_PROFILE", "full", raising=False)
    freeze(patch, case.now)
    ttl = timedelta(seconds=verification_ttl())
    for age, label in ((ttl + EDGE, "r32a-old"), (ttl, "r32a-edge"), (ttl - EDGE, "r32a-new")):
        fill(StorageCapabilityState, {}, logical_role=label, identity={}, configuration_fingerprint="x" * 64, verified_at=case.now - age)
    listed = {row["label"] for row in invoke()["storage"]}
    assert listed == {"r32a-edge", "r32a-new"}, (case.name, listed)


_Q = "operations.cloud_quotas"
CASES = {
    key(_Q + ".email_projection", "email_accounts"): callable_case(key(_Q + ".email_projection", "email_accounts"), email),
    key(_Q + ".storage", "reserve_upload"): callable_case(key(_Q + ".storage", "reserve_upload"), free_profile(reserve)),
    key(_Q + ".sampling", "sample_storage_chunk"): callable_case(key(_Q + ".sampling", "sample_storage_chunk"), free_profile(sample_chunk)),
    key(_Q + ".sampling", "_publish"): callable_case(key(_Q + ".sampling", "_publish"), free_profile(publish)),
    key("operations.views_live", "_event_stream"): callable_case(key("operations.views_live", "_event_stream"), event_stream),
    key("operations.views_metrics", "_collect"): callable_case(key("operations.views_metrics", "_collect"), metrics),
    key("operations.deployment_projection", "deployment_projection"): callable_case(key("operations.deployment_projection", "deployment_projection"), deployment),
}


def _usage(invoke, case, patch):
    free_usage(invoke, case, patch)
    free_usage_tenant(invoke, case, patch)


CASES[key(_Q + ".projection", "free_usage")] = callable_case(key(_Q + ".projection", "free_usage"), free_profile(_usage))
DATABASE_CASES = set(CASES) - {key("operations.views_live", "_event_stream")}

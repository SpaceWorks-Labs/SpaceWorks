"""Round 31 shard 06 (decisions 627, 760, 1012): ``submissions.obligations.reconcile`` on a persisted custody receipt (mk_world, New York space), real function body.

The explicit ``now`` and ``timezone.now()`` are both pinned to the probe instant; the storage double reports a delete error, so a receipt that gets PAST the time gates ends in ``storage_cleanup_pending`` (observable on the
row) without any quota settlement.

* due gate     ``next_attempt_at > now`` skips; AT the instant it runs (an asset still owns the bytes, so the receipt is pushed ``now + 6 h`` ELAPSED hours)
* lease gate   ``lease_until > now`` skips; AT the instant the lease is free again (same observable)
* write fence  with the asset PURGED (recipe of ``tests/events/programme/uploads/test_retained_recovery.py``: the immutable-delete GUC removes the asset row, the receipt survives) ``write_not_after + 1 min > now``
  pushes the receipt to that instant untouched; from it on the receipt is leased, the fake S3 is cleaned and the receipt is fully released. Runs autocommit (``TRANSACTIONAL_CASES``).
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r16_12_census_D04 import _obligation
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)
MINUTE = timedelta(minutes=1)


class _Client:
    def get_paginator(self, name):
        return NS(paginate=lambda **kw: [{"Versions": [{"Key": kw["Prefix"], "VersionId": "v1"}]}])

    def delete_objects(self, **kw):
        return {"Errors": [{"Code": "InternalError"}]}


def reconcile(case, patch):
    from apps.events.submissions.obligations import reconcile as run
    end = case.bounds[1]
    own, _ = tenants(mk_world(case))
    storage = NS(client=_Client(), bucket="b")
    probes = (end - EDGE, end, end + EDGE)

    def attempt(row, at):
        freeze(patch, at)
        assert run(row.pk, storage=storage, now=at) is False
        row.refresh_from_db()
    for build, resting in ((_obligation("next_attempt_at"), end), (_obligation("lease_until", next_attempt_at=lambda tenant, value: value - DAY), end - DAY)):
        for at, passes in zip(probes, (False, True, True), strict=True):
            row = build(own, end)
            attempt(row, at)
            assert row.next_attempt_at == (at + 6 * 60 * MINUTE if passes else resting), (case.name, at)
            assert row.attempts == 0, (case.name, at)  # an existing asset owns cleanup: no lease is taken
    from django.db import connection, transaction
    from django.utils import timezone
    from apps.backup.models import DeploymentRecoveryState
    from apps.events.submissions.models_assets import EventAssetObligation, HackathonParticipantAsset
    from apps.events.submissions.storage import EventAssetStorage
    from apps.makerspaces.storage_events_programme import EventAssetStoragePool
    from tests.events.programme.uploads.fake_storage import FakeS3
    from tests.events.programme.uploads.test_pool_receipts import asset_fixture
    DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": "normal"})
    for at, passes in zip(probes, (False, True, True), strict=True):
        event, asset = asset_fixture("r31-fence-" + uuid4().hex[:8])
        HackathonParticipantAsset.objects.filter(pk=asset.pk).update(upload_not_after=end - MINUTE)
        with transaction.atomic():
            EventAssetStoragePool().apply_locked(event=event, asset_uuid=asset.public_id, operation="reserve", bytes=80)
        receipt = EventAssetObligation.objects.get(asset_uuid=asset.public_id)
        assert receipt.write_not_after == end - MINUTE, case.name
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("SET LOCAL app.allow_immutable_delete='on'")
            cursor.execute("DELETE FROM events_hackathonparticipantasset WHERE id=%s", [asset.pk])
        EventAssetObligation.objects.filter(pk=receipt.pk).update(next_attempt_at=end - 2 * DAY)  # due: the stored real-clock instant is far after the frozen probe
        fake = FakeS3()
        fake.put_object(Bucket="private", Key=asset.staging_key, Body=b"late")
        freeze(patch, at)
        got = run(receipt.pk, storage=EventAssetStorage(fake, fake, "private"), now=at)
        receipt.refresh_from_db()
        assert got is passes, (case.name, at)
        if passes:
            assert (receipt.attempts, receipt.fully_released, bool(fake.objects[asset.staging_key])) == (1, True, False), (case.name, at)
        else:
            assert (receipt.attempts, receipt.next_attempt_at, receipt.fully_released) == (0, end, False), (case.name, at)


CASES = {key("events.submissions.obligations", "reconcile"): reconcile}
TRANSACTIONAL_CASES = frozenset(CASES)

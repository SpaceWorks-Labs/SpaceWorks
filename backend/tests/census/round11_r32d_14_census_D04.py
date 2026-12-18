"""Round 32 lane D shard 14 (decisions 627, 760, 1016): backup restore bookkeeping (persisted worlds of ``tests/backup``; no database dump or pg client is involved), real function bodies.

* ``object_restore.reconcile_rollback_journal``  every recreated rollback-object row is retained for 7 ELAPSED days from the call instant (``expires_at = now + 7 d``); reconciling again later re-leases the same row
  from the new instant, and a journal that does not exist answers 0 without touching anything
* ``station_revocation.revoke_station_credentials``  every credential is disabled and every open operator lease is revoked at ONE instant (the call's ``now``, else the clock); a space-scoped revocation leaves other
  spaces alone and an already revoked lease keeps its original instant
"""
import json
from datetime import timedelta
from uuid import uuid4

import pytest

from tests.census.ad_common_census_D04 import edges, freeze
from tests.census.scenarios_census_D04 import key

WEEK = timedelta(days=7)


def rollback_journal(case, patch):
    import tempfile
    from pathlib import Path
    from apps.backup import object_restore
    from apps.backup.models import RestoreRollbackObject
    from tests.backup.test_object_restore import restore_fixture
    restore, space = restore_fixture()
    intent = {"effect": "rollback_intent", "row_id": 7, "bucket": "private-bucket", "bucket_kind": RestoreRollbackObject.BucketKind.PRIVATE, "makerspace_id": space.pk, "module_key": "events",
              "source_key": "events/r32d/image.jpg", "copy_key": f"rollback/{restore.pk}/events/r32d/image.jpg", "absent": False, "source_version_id": "", "size_bytes": 0}
    patch.setattr(object_restore.storage, "client", lambda: object())
    patch.setattr(object_restore, "_head", lambda *_args: {"ContentLength": 73})
    with tempfile.TemporaryDirectory(prefix="r32d-journal-") as folder:
        journal = Path(folder, "swap.jsonl")
        assert object_restore.reconcile_rollback_journal(restore, Path(folder, "missing.jsonl")) == 0
        journal.write_text(json.dumps(intent) + "\n", encoding="utf-8")
        for at in edges(case):
            freeze(patch, at)
            assert object_restore.reconcile_rollback_journal(restore, journal) == 1
            row = RestoreRollbackObject.objects.get(restore=restore)
            assert row.expires_at == at + WEEK and row.size_bytes == 73, (case.name, at)


def revoke(case, patch):
    from django.conf import settings
    from cryptography.fernet import Fernet
    from django.core.cache import cache
    from apps.backup.station_revocation import revoke_station_credentials
    from apps.makerspaces.models_station_leases import StationOperatorLease
    from apps.makerspaces.models_stations import StationCredential
    from tests.account_split.sweep_g1_helpers import event_staff as make_staff
    from tests.makerspaces.test_kiosk_stations import ORIGIN, create, kiosk_space
    patch.setattr(settings, "API_CLIENT_ENC_KEY", Fernet.generate_key().decode("ascii"), raising=False)
    patch.setattr(settings, "EVENT_STATION_PIN_PEPPER", "test-only-independent-station-pepper", raising=False)
    patch.setattr(settings, "CORS_ALLOWED_ORIGINS", [ORIGIN], raising=False)
    cache.clear()
    first, second = kiosk_space("r32d-st-" + uuid4().hex[:8]), kiosk_space("r32d-st-" + uuid4().hex[:8])
    for space in (first, second):
        create(make_staff(space), space)
    at, other = edges(case)[1], edges(case)[2]
    freeze(patch, other)
    assert revoke_station_credentials(makerspace=first) == 1
    credential = StationCredential.objects.get(station__makerspace=first)
    assert not credential.is_enabled and credential.disabled_at == other and credential.updated_at == other, (case.name, other)
    assert StationCredential.objects.get(station__makerspace=second).is_enabled, case.name
    assert StationOperatorLease.objects.filter(station__makerspace=second, revoked_at__isnull=False).count() == 0
    freeze(patch, at + timedelta(days=1))
    assert revoke_station_credentials(now=at) == 2
    assert not StationCredential.objects.filter(is_enabled=True).exists()
    assert StationCredential.objects.get(station__makerspace=second).disabled_at == at, (case.name, "an explicit now wins over the clock")
    assert StationCredential.objects.get(station__makerspace=first).disabled_at == at


_B = "backup."
CASES = {key(_B + "object_restore", "reconcile_rollback_journal"): rollback_journal, key(_B + "station_revocation", "revoke_station_credentials"): revoke}
TRANSACTIONAL_CASES = {key(_B + "station_revocation", "revoke_station_credentials")}
DATABASE_CASES = {key(_B + "object_restore", "reconcile_rollback_journal")}

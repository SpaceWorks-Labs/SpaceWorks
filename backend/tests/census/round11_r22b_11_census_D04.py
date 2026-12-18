"""Round 22B shard 11 (decisions 627, 898): a registered restore point stamps its start / completion and its retention end.

* ``space_extract._register``  the extracted per-space restore point is created at ``now`` (started == completed == now) and expires an
                               ELAPSED ``retention_days`` later (exact ``timedelta`` maths on the instant, across DST / month / leap / year ends)
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r22b_world_census_D04 import freeze, tenants
from tests.census.scenarios_census_D04 import EDGE, key


def register(invoke, case, patch):
    from apps.backup import space_extract as module
    from apps.backup.models import PlatformBackupSettings
    own, _ = tenants(mk_world(case))
    patch.setattr(module.storage, "upload_archive", lambda object_key, path: None)
    patch.setattr(module.storage, "delete_archive", lambda object_key: None)
    patch.setattr(module, "sha256_file", lambda path: "a" * 64)
    patch.setattr(module.os.path, "getsize", lambda path: 10)
    days = PlatformBackupSettings.load().retention_days
    start, end = case.bounds
    for now in (start - EDGE, end - EDGE, end):
        freeze(patch, now)
        archive = invoke(own.actor, own.space, uuid4(), "/census.tar.age", {"census": 1}, {"archive_id": "source"})
        archive.refresh_from_db()
        assert archive.started_at == now and archive.completed_at == now, (case.name, now)
        assert archive.expires_at == now + timedelta(days=days), (case.name, now)
        assert (archive.expires_at - archive.completed_at).total_seconds() == days * 86400, (case.name, "elapsed days")


_REGISTER = key("backup.space_extract", "_register")
CASES = {_REGISTER: callable_case(_REGISTER, register)}
DATABASE_CASES = set(CASES)

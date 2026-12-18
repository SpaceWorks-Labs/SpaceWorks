"""Round 16 shard 06 (decisions 760, 898): the managed-hosting capture pause and staging leases (backup/managed).

Every check freezes ``timezone.now`` at ``end - 1us``, ``end``, ``end + 1us`` (``end`` = the scenario day's New York end) over fresh rows of the deployment-wide singletons:

* ``writers.pause_capture``  ``paused_at`` is the call instant and ``drain_until = now + presign ttl + transfer bound`` (a later issued presign lease extends it); a retry by the owner never shortens it
* ``writers.assert_capture_drained``  the pause is drained AT ``drain_until`` (``now < drain_until`` refuses, equality is drained)
* ``presigns.register_presign``  the presign lease ends ``seconds + transfer bound`` after the call
* ``staging.materialize``  a staged ciphertext is readable while ``expires_at > now`` (the instant it expires it refuses)
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from django.conf import settings

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

GUARD = NS(assert_valid=lambda: None)
HOUR, DAY = timedelta(hours=1), timedelta(days=1)


def edges(case):
    end = case.bounds[1]
    return end, (end - EDGE, end, end + EDGE)


def state(**given):
    from apps.backup.models import ManagedCaptureState, ManagedPresignLease
    ManagedPresignLease.objects.all().delete()
    values = {"generation": 1, "paused_by": None, "paused_at": None, "drain_until": None, **given}
    return ManagedCaptureState.objects.update_or_create(pk=1, defaults=values)[0]


def pause(invoke, case, patch):
    from apps.backup.managed.models_staging import ManagedPresignLease
    end, probes = edges(case)
    for at in probes:
        owner = uuid4()
        state()
        freeze(patch, at)
        held = invoke(owner, GUARD, max_presign_ttl=300, transfer_bound=60)
        assert (held.paused_by, held.paused_at, held.drain_until) == (owner, at, at + timedelta(seconds=360)), (case.name, at)
        freeze(patch, at + HOUR)
        again = invoke(owner, GUARD, max_presign_ttl=300, transfer_bound=60)
        assert again.paused_at == at and again.drain_until == at + timedelta(seconds=360), (case.name, at, "retry shortened")
        state()
        lease = fill(ManagedPresignLease, {}, generation=1, expires_at=at + DAY)
        freeze(patch, at)
        extended = invoke(uuid4(), GUARD, max_presign_ttl=300, transfer_bound=60)
        assert extended.drain_until == lease.expires_at, (case.name, at, "a later presign must extend the drain")


def drained(invoke, case, patch):
    from apps.backup.managed.writers import WriterFenceError
    end, probes = edges(case)
    for at, done in zip(probes, (False, True, True), strict=True):
        owner = uuid4()
        state(paused_by=owner, paused_at=end - HOUR, drain_until=end)
        freeze(patch, at)
        try:
            got = invoke(owner, GUARD) == 1
        except WriterFenceError:
            got = False
        assert got is done, (case.name, at)


def presign(invoke, case, patch):
    from apps.backup.managed.models_staging import ManagedPresignLease
    end, probes = edges(case)
    patch.setattr(settings, "SPACEWORKS_DEPLOYMENT_MODE", "managed", raising=False)
    patch.setattr("apps.operations.cloud_runtime.check", lambda *args, **kwargs: None)
    bound = getattr(settings, "MANAGED_UPLOAD_TRANSFER_BOUND_SECONDS", 0)
    for at in probes:
        state()
        freeze(patch, at)
        invoke(100)
        lease = ManagedPresignLease.objects.get()
        assert lease.expires_at == at + timedelta(seconds=100 + bound), (case.name, at)


def materialize(invoke, case, patch):
    from apps.backup.managed import staging
    from apps.backup.models import ManagedStagedObject
    end, probes = edges(case)
    patch.setattr(staging, "_client", lambda row=None: (NS(close=lambda: None), {}))
    patch.setattr(staging, "_download", lambda client, row, destination: destination.write_bytes(b"x"))
    for at, readable in zip(probes, (True, False, False), strict=True):
        row = fill(ManagedStagedObject, {}, identity={}, available=True, expires_at=end)
        freeze(patch, at)
        try:
            with invoke(staging.PREFIX + str(row.pk)):
                got = True
        except ValueError as error:
            assert "unavailable or expired" in str(error), (case.name, at)
            got = False
        assert got is readable, (case.name, at)


_W, _P, _S = "backup.managed.writers", "backup.managed.presigns", "backup.managed.staging"
_TABLE = ((_W, "pause_capture", pause), (_W, "assert_capture_drained", drained), (_P, "register_presign", presign),
          (_S, "materialize", materialize))
CASES = {key(module, name): callable_case(key(module, name), witness) for module, name, witness in _TABLE}
DATABASE_CASES = set(CASES)

"""Round 15 lane B shard 12 (decisions 760, 898): ELAPSED-duration stamps and staleness windows (decision 898: seconds / minutes are never calendar spans).

* ``operations.cloud_quotas.projection.sample``  a usage sample is "stale" strictly after 1800 s (30 min) of age
* ``makerspaces.membership_refund_suggestion.suggestion``  the suggestion is assessed at ONE instant: the caller's ``now`` (or the clock read once)
* ``makerspaces.storage_reservations.cover_authorization`` / ``operations.cloud_quotas.storage.cover_upload_authorization``  a reservation's expiry only ever MOVES OUT to ``now + ttl`` (``max(old, now + ttl)``),
  stored exactly, never shortened and never moved for an expiry that is already later
* ``operations.cloud_jobs.journal.prepare``  a first-seen task is due NOW when critical, else ``now + minutes`` ELAPSED minutes
"""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

MIN = timedelta(minutes=1)


def _sample(operation):
    def exercise(invoke, case, patch):
        now = case.now
        freeze(patch, now)
        age = timedelta(seconds=1800)
        states = [invoke(used=10, cap=100, sampled_at=now - age + EDGE)["state"], invoke(used=10, cap=100, sampled_at=now - age)["state"],
                  invoke(used=10, cap=100, sampled_at=now - age - EDGE)["state"]]
        assert states == ["ok", "ok", "stale"]
        assert invoke(used=80, cap=100, sampled_at=now)["state"] == "warning" and invoke(used=100, cap=100, sampled_at=now)["state"] == "reached"
        assert invoke(used=None, cap=100, sampled_at=now)["state"] == "unknown"
    return callable_case(operation, exercise)


def _suggestion(operation):
    def exercise(invoke, case, patch):
        from apps.makerspaces import membership_refund_suggestion as module
        from apps.payments import refund_policy
        seen = []
        patch.setattr(refund_policy, "assess", lambda payment, *, reason_code, cancelled_at=None: seen.append(cancelled_at)
                      or (Decimal("5"), {"rule": "policy", "band": "full"}))
        payment = NS(subject_type=module.MEMBERSHIP_SUBJECTS[0], status="paid_online", currency="USD")
        result = invoke(payment, now=case.now)
        assert seen == [case.now] and result["applies"] and result["suggested_amount"] == Decimal("5")
        freeze(patch, case.now + EDGE)
        invoke(payment)
        assert seen == [case.now, case.now + EDGE]
    return callable_case(operation, exercise)


def _extend(row_for, call):
    def exercise(invoke, case, patch):
        ttl, now = 300, case.now
        freeze(patch, now)
        for stored, expected in ((now + timedelta(seconds=ttl) - EDGE, now + timedelta(seconds=ttl)), (now + timedelta(seconds=ttl), now + timedelta(seconds=ttl)),
                                 (now + timedelta(seconds=ttl) + EDGE, now + timedelta(seconds=ttl) + EDGE), (now - MIN, now + timedelta(seconds=ttl))):
            row = row_for(case, stored)
            call(invoke, row, ttl)
            row.refresh_from_db()
            assert row.expires_at == expected, (stored, row.expires_at)
    return exercise


def _space_row(case, stored):
    from apps.makerspaces.models_storage_reservations import StorageQuotaReservation
    world = mk_world(case)
    return fill(StorageQuotaReservation, world.ctx, makerspace=world.space, expires_at=stored, object_key="census/" + uuid4().hex)


def _cloud_row(case, stored):
    from apps.operations.models import CloudObjectReservation
    return fill(CloudObjectReservation, {}, expires_at=stored, state="reserved", server_owned=False)


def _prepare(operation):
    def exercise(invoke, case, patch):
        from apps.operations.models import CloudTaskState
        now = case.now
        freeze(patch, now)
        tasks = [NS(key="census-critical", critical=True, minutes=15), NS(key="census-lazy", critical=False, minutes=15)]
        rows = invoke(tasks)
        assert rows["census-critical"].next_due_at == now and rows["census-lazy"].next_due_at == now + 15 * MIN
        freeze(patch, now + 5 * MIN)
        invoke(tasks)  # already known: never moved
        assert CloudTaskState.objects.get(key="census-lazy").next_due_at == now + 15 * MIN
    return callable_case(operation, exercise)


_P, _S, _R = "operations.cloud_quotas.projection", "makerspaces.membership_refund_suggestion", "makerspaces.storage_reservations"
_C, _J = "operations.cloud_quotas.storage", "operations.cloud_jobs.journal"
CASES = {
    key(_P, "sample"): _sample(key(_P, "sample")),
    key(_S, "suggestion"): _suggestion(key(_S, "suggestion")),
    key(_R, "cover_authorization"): callable_case(key(_R, "cover_authorization"), _extend(
        _space_row, lambda invoke, row, ttl: invoke(row.object_key, ttl))),
    key(_C, "cover_upload_authorization"): callable_case(key(_C, "cover_upload_authorization"), _extend(
        _cloud_row, lambda invoke, row, ttl: invoke(row.pk, ttl=ttl))),
    key(_J, "prepare"): _prepare(key(_J, "prepare")),
}
DATABASE_CASES = {key(_R, "cover_authorization"), key(_C, "cover_upload_authorization"), key(_J, "prepare")}

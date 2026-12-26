"""A large purge never makes a person's deleted picture wait: urgent receipts first, batches in a time budget."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.makerspaces import purge_object_receipts, purge_object_references
from apps.makerspaces.models_purge_receipts import TenantPurgeObjectReceipt
from apps.storage_capabilities.contracts import CapabilityError
from tests.makerspaces.test_purge_shared_files_unit import buckets, locked, receipts  # noqa: F401


@pytest.fixture
def many(monkeypatch, receipts):  # noqa: F811
    now = timezone.now()
    receipts.rows[:] = [TenantPurgeObjectReceipt(
        pk=pk, storage_endpoint="http://store", bucket="pictures", object_key=f"{pk}.png", next_reconcile_at=now)
        for pk in range(1, 251)]
    monkeypatch.setattr(purge_object_references, "named_query", lambda *_args: [])
    return receipts


def test_people_come_first_then_first_deletes_then_rechecks():
    asked = {}

    class Rows:
        def exclude(self, **kw):
            asked["skip"] = kw
            return self

        def order_by(self, *order):
            asked["sql"] = str(TenantPurgeObjectReceipt.objects.order_by(*order).query)
            return self

        def values_list(self, *_names):
            return list(range(9))

    assert purge_object_receipts._most_urgent(Rows(), skip={4}, size=3) == [0, 1, 2]
    order = asked["sql"].split("ORDER BY")[1]
    steps = ['"source_makerspace_id_snapshot" = 0 THEN 0', '"last_reconciled_at" IS NULL THEN 1', "ELSE 2",
             '"next_reconcile_at" ASC']
    found = [order.index(step) for step in steps]
    assert found == sorted(found) and asked["skip"] == {"pk__in": {4}}


def test_the_hourly_run_goes_on_after_the_first_batch(many):
    assert purge_object_receipts.reconcile_purge_objects() == 250
    assert len(many.deleted) == len(set(many.deleted)) == 250


@pytest.mark.parametrize("options", [{"makerspace_id": 7}, {"limit": 100}])
def test_a_call_in_a_request_or_with_a_limit_does_one_batch(monkeypatch, many, options):
    monkeypatch.setattr(TenantPurgeObjectReceipt.objects, "filter", lambda **_kw: SimpleNamespace(filter=lambda **_kw: None))
    assert purge_object_receipts.reconcile_purge_objects(**options) == 100


def test_a_chunk_of_the_free_profile_does_one_batch(monkeypatch, many):
    """Its few seconds would run out, and every later receipt would only be put off."""
    monkeypatch.setattr(purge_object_receipts.bounded, "active", lambda: True)
    assert purge_object_receipts.reconcile_purge_objects() == 100


def test_the_run_ends_when_its_time_is_over(monkeypatch, many):
    clock = iter(range(0, 10_000, 2))  # every look at the clock is two seconds later
    monkeypatch.setattr(purge_object_receipts, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    monkeypatch.setattr(purge_object_receipts, "RUN_SECONDS", 300)
    assert purge_object_receipts.reconcile_purge_objects() == 149
    assert many.rows[149].last_reconciled_at is None  # still due, so the next run starts there


def test_receipts_that_stay_due_come_once_in_a_run(monkeypatch, many):
    """Another worker holds the first batch. Without the skip the run would ask for the same rows until its time ends."""
    real, tried = purge_object_receipts._reconcile_one, []
    monkeypatch.setattr(purge_object_receipts, "_reconcile_one", lambda pk, *args, **kw: (
        tried.append(pk), pk > 100 and real(pk, *args, **kw))[1])
    assert purge_object_receipts.reconcile_purge_objects() == 150
    assert tried == list(range(1, 251))


def test_a_restore_that_starts_during_the_run_ends_it(monkeypatch, many):
    normal = iter([True, False])
    monkeypatch.setattr(purge_object_receipts.DeploymentRecoveryState, "objects", SimpleNamespace(
        filter=lambda **_kw: SimpleNamespace(exists=lambda: next(normal))))
    assert purge_object_receipts.reconcile_purge_objects() == 100


def test_a_lost_fence_or_an_unknown_answer_ends_the_run(monkeypatch, many):
    one = Mock(side_effect=CapabilityError("storage_attempt_fenced"))
    monkeypatch.setattr(purge_object_receipts, "_reconcile_one", one)
    with pytest.raises(CapabilityError):
        purge_object_receipts.reconcile_purge_objects()
    one.side_effect = purge_object_references.ObjectUseUnknown
    assert purge_object_receipts.reconcile_purge_objects() == 0
    assert one.call_count == 2

"""A limit counts rows worked on, not rows read: rows that wait, or whose space refuses the write, never end the run for
the rows behind them (R31 L5-L7, L15). No database."""
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace as Row

import pytest
from django.db.models.query import QuerySet
from django.utils import timezone

from apps.operations.cloud_jobs import bounded

CLOSED, OPEN = 5, 6


@pytest.fixture
def due(monkeypatch):
    """What `bounded.page` reads: the given rows, cut where the query itself is cut. The space CLOSED refuses."""
    rows, asked = [], []

    @contextmanager
    def gate(space_id, *, operation, counts):
        asked.append(space_id)
        counts["skipped"] = counts.get("skipped", 0) + (space_id == CLOSED)
        yield space_id != CLOSED

    monkeypatch.setattr(bounded, "page", lambda found, _label: iter(rows[:found.query.high_mark]))
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.fanout_tenant_write", gate)
    monkeypatch.setattr("apps.makerspaces.scheduled_scope.live_space_ids", lambda *_a, **_k: {OPEN})
    yield rows
    assert asked.count(CLOSED) <= 1  # a closed space is asked once in a run, not once for each of its rows


@pytest.mark.parametrize(("spaces", "acts", "done"), [
    ([CLOSED, CLOSED, CLOSED, OPEN], {4}, [4]),
    ([OPEN] * 4, {4}, [4]),  # the first three wait for a payment: nothing happens to them
    ([OPEN] * 4, {1, 2, 3, 4}, [1, 2]),  # the soonest first, and no more than the limit
], ids=["closed-space", "waiting-terms", "limit"])
def test_membership_renewals(monkeypatch, due, spaces, acts, done):
    from apps.makerspaces import membership_renewals as renewals

    charged = []

    def run_one(term_id, _now, counts):
        if term_id in acts:
            charged.append(term_id)
            counts["charged"] += 1

    due.extend(Row(pk=pk, membership=Row(makerspace=Row(pk=space))) for pk, space in enumerate(spaces, 1))
    monkeypatch.setattr(renewals.rbac, "scope_for_scheduled_work", lambda found, **_k: found)
    monkeypatch.setattr(renewals, "module_enabled", lambda *_a: True)
    monkeypatch.setattr(renewals, "_run_one", run_one)
    counts = renewals.run_membership_renewals(now=timezone.now(), limit=2)
    assert charged == done and counts["charged"] == len(done)


@pytest.mark.parametrize(("spaces", "done"), [([CLOSED] * 3 + [OPEN], [4]), ([OPEN] * 4, [1, 2])])
def test_shop_sale_costs(monkeypatch, due, spaces, done):
    from apps.shop import consumable_costs, models

    worked = []
    due.extend(Row(pk=pk, makerspace_id=space, order_id=pk) for pk, space in enumerate(spaces, 1))
    monkeypatch.setattr(consumable_costs, "transaction", Row(atomic=nullcontext))
    monkeypatch.setattr("apps.core.lock_order.lock_makerspaces", lambda *_a, **_k: None)
    monkeypatch.setattr(models, "ShopOrder", Row(objects=Row(select_for_update=lambda: Row(
        filter=lambda *, pk, makerspace_id: Row(first=lambda: worked.append(pk))))))
    consumable_costs.sweep_sale_costs(limit=2)
    assert worked == done


@pytest.mark.parametrize(("spaces", "done"), [([CLOSED] * 3 + [OPEN], [4]), ([OPEN] * 4, [1, 2])])
def test_deletions_of_page_files(monkeypatch, due, spaces, done):
    from apps.makerspaces import public_page_asset_cleanup as cleanup

    real, deleted = cleanup.Cleanup, []

    def fetch(found):
        assert found.model is real
        found._result_cache = list(range(1, len(spaces) + 1))[:found.query.high_mark]

    monkeypatch.setattr(cleanup, "Cleanup", Row(objects=Row(
        filter=real.objects.filter, get=lambda pk: Row(owner_kind="makerspace", owner_id=spaces[pk - 1]))))
    monkeypatch.setattr(cleanup, "clean_object", lambda pk: deleted.append(pk) or True)
    monkeypatch.setattr(QuerySet, "_fetch_all", fetch)
    monkeypatch.setattr(QuerySet, "iterator", lambda *_a, **_k: iter(()))
    monkeypatch.setattr(QuerySet, "exists", lambda _found: True)
    counts = cleanup.sweep(limit=2)
    assert deleted == done and counts == {"deleted": len(done), "skipped": spaces.count(CLOSED), "failed": 0}


@pytest.mark.parametrize(("spaces", "done"), [([CLOSED] * 3 + [OPEN], [4]), ([OPEN] * 4, [1, 2])])
def test_prepaid_quotes_that_ran_out(monkeypatch, due, spaces, done):
    from apps.machines import job_sweeps

    declined = []
    due.extend(Row(pk=pk, makerspace_id=space) for pk, space in enumerate(spaces, 1))
    monkeypatch.setattr(job_sweeps, "LIMIT", 2)
    monkeypatch.setattr(job_sweeps.rbac, "scope_for_scheduled_work", lambda found, **_k: found)
    rows = job_sweeps._rows(job_sweeps.Job.objects.all(), "prepaid_expired", "quote_expires_at")
    job_sweeps._each(rows, "prepaid_expired", {}, lambda row: declined.append(row.pk))
    assert declined == done

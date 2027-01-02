"""A limit counts rows worked on, not rows read: rows that wait, or whose space refuses the write, never end the run for
the rows behind them (R31 L5-L7, L15, N5, N6). No database."""
from contextlib import contextmanager, nullcontext
from datetime import timedelta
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

    monkeypatch.setattr(bounded, "page", lambda found, _label, **_more: iter(rows[:found.query.high_mark]))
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


def test_a_deletion_that_raises_counts_as_tried(monkeypatch, due):
    """One shared fault must not try every deletion in one run (N6), in a space and in an organization."""
    from apps.makerspaces import public_page_asset_cleanup as cleanup

    def broken(pk):
        tried.append(pk)
        raise RuntimeError("shared fault")

    real = cleanup.Cleanup
    monkeypatch.setattr(QuerySet, "_fetch_all", lambda found: setattr(found, "_result_cache", [1, 2, 3, 4]))
    monkeypatch.setattr(QuerySet, "iterator", lambda *_a, **_k: iter(()))
    monkeypatch.setattr(QuerySet, "exists", lambda _found: True)
    monkeypatch.setattr(cleanup, "clean_object", broken)
    for kind in ("makerspace", "organization"):
        tried = []
        monkeypatch.setattr(cleanup, "Cleanup", Row(objects=Row(
            filter=real.objects.filter, get=lambda pk, kind=kind: Row(owner_kind=kind, owner_id=OPEN))))
        assert cleanup.sweep(limit=2) == {"deleted": 0, "skipped": 0, "failed": 2} and tried == [1, 2]


def test_a_repeated_checkout_counts_as_work(monkeypatch):
    """It asks the payment provider, so it counts towards the limit like a first one (N5)."""
    from apps.makerspaces import membership_renewals as renewals

    asked, now = [], timezone.now()
    space = Row(pk=OPEN, timezone="UTC")
    member = Row(pk=1, user=Row(is_active=True), user_id=1, makerspace=space, makerspace_id=OPEN, status="active",
                 renewal_cancelled_at=None)
    term = Row(pk=9, membership=member, membership_id=1, status="active", ends_at=now, grace_until=now + timedelta(days=3),
               renewal_credit_review_at=None, renewal_covered_at=None, renewal_payment=None, renewal_payment_id=4,
               renewal_attempts=1, renewal_retry_at=now,
               plan=Row(is_active=True, renews=True, renewal_open_days=7, renewal_retries=3))
    rows = Row(get=lambda **_k: term, select_for_update=lambda: Row(get=lambda **_k: term))
    member_rows = Row(select_for_update=lambda: Row(get=lambda **_k: member))
    monkeypatch.setattr(renewals, "renewal_terms", lambda *_a: rows)
    monkeypatch.setattr(renewals.rbac, "scope_for_scheduled_work", lambda *_a, **_k: member_rows)
    monkeypatch.setattr(renewals, "transaction", Row(atomic=nullcontext, on_commit=lambda call: call()))
    monkeypatch.setattr(renewals, "lock_obligation_owner", lambda user: user)
    monkeypatch.setattr(renewals, "automatic", lambda _term: True)
    monkeypatch.setattr(renewals, "to_local", lambda _space, moment: moment)
    monkeypatch.setattr(renewals, "attempt_checkout", lambda pk, _now: asked.append(pk))
    monkeypatch.setattr("apps.makerspaces.guards.require_module_locked", lambda *_a: None)
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.assert_write_allowed", lambda *_a: None)
    monkeypatch.setattr("apps.makerspaces.membership_freeze.is_frozen", lambda _member: False)
    monkeypatch.setattr("apps.makerspaces.membership_renewal_conditions.target_plan", lambda *_a: Row(renewal_price=5))
    monkeypatch.setattr("apps.makerspaces.membership_plan_payment_mode.is_free", lambda _plan: False)
    monkeypatch.setattr("apps.payments.availability.charge_tracking_enabled", lambda *_a: True)
    counts = dict.fromkeys(("expired", "charged", "skipped", "failed", "opened", "retried"), 0)
    renewals._process(9, now, counts)
    assert asked == [9]
    assert counts["retried"] == 1 and sum(counts.values()) == 1


def test_repeated_checkouts_end_the_run_at_the_limit(monkeypatch, due):
    from apps.makerspaces import membership_renewals as renewals

    asked = []

    def run_one(term_id, _now, counts):
        asked.append(term_id)
        counts["retried"] += 1

    due.extend(Row(pk=pk, membership=Row(makerspace=Row(pk=OPEN))) for pk in range(1, 5))
    monkeypatch.setattr(renewals.rbac, "scope_for_scheduled_work", lambda found, **_k: found)
    monkeypatch.setattr(renewals, "module_enabled", lambda *_a: True)
    monkeypatch.setattr(renewals, "_run_one", run_one)
    assert renewals.run_membership_renewals(now=timezone.now(), limit=2)["retried"] == 2
    assert asked == [1, 2]

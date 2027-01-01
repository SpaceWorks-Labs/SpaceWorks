"""A row that fails in the loan pickup job is counted, so the run says it failed, and the next row still runs (R31).
No database."""
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace as Row

import pytest

from apps.hardware_requests import request_lifecycle, waitlist
from apps.operations.sweep_isolation import collect
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed


@pytest.fixture
def sweep(monkeypatch):
    """Both loops over the rows 1 and 2, each in an open space."""
    @contextmanager
    def gate(_space_id, *, operation, counts):
        yield True

    rows = [Row(pk=1, makerspace_id=5), Row(pk=2, makerspace_id=5)]
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.fanout_tenant_write", gate)
    monkeypatch.setattr("apps.operations.cloud_jobs.bounded.page", lambda _rows, _label, **_more: iter(rows))
    monkeypatch.setattr("apps.accounts.rbac.scope_for_scheduled_work", lambda found, **_more: found)
    monkeypatch.setattr("apps.makerspaces.scheduled_scope.live_space_ids", lambda *_a: {5})


CLOSED = SourceMigrationGateClosed("closed", purpose="migration", source_state="frozen")


@pytest.mark.parametrize(("error", "failed"), [(RuntimeError("fixture failure"), 1), (CLOSED, 0)])
def test_an_offer_that_cannot_lapse_is_counted_unless_its_space_closed(monkeypatch, sweep, error, failed):
    released = []

    def locked(entry):
        if entry.pk == 1:
            raise error
        return Row(pk=2, status="offered", makerspace=None, offer_expires_at=None, product_id=7)

    monkeypatch.setattr(waitlist, "transaction", Row(atomic=nullcontext))
    monkeypatch.setattr(waitlist, "_locked", locked)
    monkeypatch.setattr(waitlist, "feature_enabled", lambda *_a: True)
    monkeypatch.setattr(waitlist, "_release", lambda entry, _status, **_more: released.append(entry.pk))
    monkeypatch.setattr(waitlist, "schedule_offers", lambda _product: None)
    with collect() as failures:
        assert waitlist.lapse_due_offers() == 1
    assert released == [2]
    assert failures.count == failed and failures.job == ("hardware_requests.lapse_due_offers" if failed else "")


@pytest.mark.parametrize(("error", "failed"), [(RuntimeError("fixture failure"), 1), (CLOSED, 0)])
def test_a_request_that_cannot_expire_is_counted_unless_its_space_closed(monkeypatch, sweep, error, failed):
    def expire(row, *, now):
        if row.pk == 1:
            raise error
        return row

    monkeypatch.setattr(request_lifecycle, "expire_request", expire)
    monkeypatch.setattr(waitlist, "lapse_due_offers", lambda **_k: 0)
    with collect() as failures:
        assert request_lifecycle.expire_due_requests() == {"expired": 1, "skipped": 1, "lapsed": 0}
    assert failures.count == failed and failures.job == ("hardware_requests.expire_due_requests" if failed else "")

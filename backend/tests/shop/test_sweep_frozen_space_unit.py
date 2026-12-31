"""Orders of a space that is frozen for a move never fill the shop job's batch (R31 O4). Without a database."""
import pytest
from django.db.models import QuerySet

from apps.makerspaces import scheduled_scope
from apps.shop import tasks


@pytest.mark.parametrize("orders", [tasks.due_lapses, tasks.missed_settlements, tasks.due_reminders])
def test_the_batch_is_taken_without_the_orders_of_a_frozen_space(monkeypatch, orders):
    asked = []

    def fetch(rows):
        if rows._result_cache is None:
            asked.append(str(rows.query))
            rows._result_cache = []

    monkeypatch.setattr(QuerySet, "_fetch_all", fetch)
    monkeypatch.setattr(scheduled_scope, "live_space_ids", lambda *_args: [7])
    assert orders(50) == []
    (sql,) = asked
    where, limit = sql.rsplit(" LIMIT ", 1)
    assert limit == "50"
    left_out = where.split('NOT ("shop_shoporder"."makerspace_id" IN (SELECT ')
    assert len(left_out) == 2
    assert '"tenant_migration_sourcemigrationgate"' in left_out[1] and "= open" in left_out[1]

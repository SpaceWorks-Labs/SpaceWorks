"""line-operations-01-r3 F1: inside a multi-space build the hosting type and plan of every space cost one query each.

DB-free: the managers are replaced by mocks that count the queries. Outside the block, or for a space the
block was not opened for, the per-space query runs exactly as before.
"""
from types import SimpleNamespace
from unittest import mock

import pytest

from apps.managed_hosting import availability, enforcement, hosting_type
from apps.managed_hosting.models import SpacePlanAssignment
from apps.managed_hosting.models_hosting_type import SpaceHostingType


def test_stored_type_reads_every_space_in_one_query_inside_the_block(monkeypatch):
    monkeypatch.setattr(hosting_type, "ABSENT_TYPE", "own")
    manager = mock.MagicMock()
    manager.filter.return_value.values_list.return_value = [(1, "hosted"), (3, "own")]
    with mock.patch.object(SpaceHostingType, "objects", manager):
        with availability.hosting_rows_snapshot([1, 2, 3]):
            answers = [hosting_type.stored_type(SimpleNamespace(pk=pk)) for pk in (1, 2, 3, 1, 2)]
    assert answers == ["hosted", "own", "own", "hosted", "own"]
    manager.filter.assert_called_once_with(makerspace_id__in=frozenset({1, 2, 3}))


def test_stored_type_queries_per_space_outside_the_block_or_for_an_unlisted_space(monkeypatch):
    monkeypatch.setattr(hosting_type, "ABSENT_TYPE", "own")
    manager = mock.MagicMock()
    manager.filter.return_value.values_list.return_value.first.return_value = "hosted"
    with mock.patch.object(SpaceHostingType, "objects", manager):
        assert hosting_type.stored_type(5) == "hosted"
        with availability.hosting_rows_snapshot([1]):
            assert hosting_type.stored_type(5) == "hosted"
    assert manager.filter.call_args_list == [mock.call(makerspace_id=5), mock.call(makerspace_id=5)]


def test_plan_assignment_reads_every_space_in_one_query_inside_the_block():
    row = SimpleNamespace(makerspace_id=1, plan=SimpleNamespace(limits={"products": 5}))
    manager = mock.MagicMock()
    manager.select_related.return_value.filter.return_value = [row]
    with mock.patch.object(SpacePlanAssignment, "objects", manager):
        with availability.hosting_rows_snapshot([1, 2]):
            found = [enforcement._assignment(SimpleNamespace(pk=pk)) for pk in (1, 2, 1)]
    assert found == [row, None, row]
    manager.select_related.assert_called_once_with("plan")
    manager.select_related.return_value.filter.assert_called_once_with(makerspace_id__in=frozenset({1, 2}))


def test_the_memo_is_gone_after_the_block_even_when_it_raises():
    with pytest.raises(RuntimeError):
        with availability.hosting_rows_snapshot([1]):
            raise RuntimeError
    assert availability.memo_row("type", 1) is availability.MISS
    assert availability.memo_row("plan", 1) is availability.MISS


def test_usage_snapshots_opens_the_memo_for_its_spaces():
    from apps.makerspaces import usage_snapshot

    seen = {}

    def fake_snapshot(space, count, notifications):
        seen[space.pk] = availability._ROWS.get()["ids"]
        return {"makerspace_id": space.pk}

    spaces = [SimpleNamespace(pk=4), SimpleNamespace(pk=9)]
    with mock.patch.object(usage_snapshot, "_snapshot", fake_snapshot), \
            mock.patch("apps.makerspaces.usage_snapshot_grouped.notification_counts", return_value={}):
        usage_snapshot.usage_snapshots(spaces)
    assert seen == {4: frozenset({4, 9}), 9: frozenset({4, 9})}
    assert availability._ROWS.get() is None

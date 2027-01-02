"""line-operations-01-r2 F1 (decision 2080), database-free: grouped usage counters for the platform dashboard."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import override_settings

from apps.makerspaces import usage_snapshot as module
from apps.makerspaces.limits_usage import _COUNTERS
from apps.makerspaces.usage_snapshot_grouped import GROUPED_COUNTERS


def test_every_quota_counter_has_a_grouped_twin():
    assert set(GROUPED_COUNTERS) == set(_COUNTERS)


def test_each_grouped_counter_runs_once_for_all_spaces():
    spaces = [SimpleNamespace(pk=pk) for pk in (1, 2, 3)]
    products = MagicMock(return_value={1: 4, 3: 1})

    def snapshot(space, count, notifications):
        return {"products": [count("products"), count("products")], "notifications": notifications}

    with patch.dict(GROUPED_COUNTERS, {"products": products}), \
            patch.object(module, "_snapshot", side_effect=snapshot), \
            patch("apps.makerspaces.usage_snapshot_grouped.notification_counts", return_value={2: {"sms": 5}}):
        result = module.usage_snapshots(spaces)
    products.assert_called_once_with(spaces)
    assert {pk: row["products"] for pk, row in result.items()} == {1: [4, 4], 2: [0, 0], 3: [1, 1]}
    assert result[2]["notifications"] == {"sms": 5} and result[1]["notifications"] == {}


def test_no_spaces_runs_no_counter():
    with patch("apps.makerspaces.usage_snapshot_grouped.notification_counts") as notifications:
        assert module.usage_snapshots([]) == {}
    notifications.assert_not_called()


@override_settings(MANAGED_PLANS_ENABLED=None)
def test_hosting_switch_is_read_once_inside_a_snapshot():
    from apps.managed_hosting import availability
    from apps.managed_hosting.models import PlatformHostingBillingSettings

    rows = MagicMock()
    rows.filter.return_value.values_list.return_value.first.return_value = True
    with patch.object(PlatformHostingBillingSettings, "objects", rows):
        with availability.hosting_enabled_snapshot():
            assert availability.hosting_enabled() is True
            assert availability.hosting_enabled() is True
        assert rows.filter.call_count == 1
        assert availability.hosting_enabled() is True
        assert rows.filter.call_count == 2

"""line-operations-02-r3 F1: the per-owner saved-view count is taken under a lock that serialises creators.

DB-free: the default lock_makerspaces mode is FOR KEY SHARE on PostgreSQL, which two creators can
hold at once; serialize=True takes FOR NO KEY UPDATE (the report path's mode), so they exclude each other.
"""
from types import SimpleNamespace
from unittest import mock

import pytest
from django.test import override_settings
from rest_framework.exceptions import ValidationError

from apps.operations import views_saved_views


def _call(count):
    actor, space = SimpleNamespace(pk=7), SimpleNamespace(pk=3)
    rows = mock.MagicMock()
    rows.filter.return_value.count.return_value = count
    with mock.patch.object(views_saved_views, "lock_makerspaces", autospec=True) as lock, \
            mock.patch.object(views_saved_views.SavedView, "objects", rows):
        views_saved_views.check_owner_view_limit(actor, space)
    return lock, rows


@override_settings(SAVED_VIEWS_PER_OWNER_LIMIT=2)
def test_the_count_is_taken_under_the_serialising_makerspace_lock():
    lock, rows = _call(1)
    lock.assert_called_once_with((3,), role="write", serialize=True)
    rows.filter.assert_called_once_with(makerspace=mock.ANY, owner=mock.ANY)


@override_settings(SAVED_VIEWS_PER_OWNER_LIMIT=2)
def test_the_lock_is_taken_before_the_limit_refusal():
    actor, space = SimpleNamespace(pk=7), SimpleNamespace(pk=3)
    rows = mock.MagicMock()
    order = []
    rows.filter.side_effect = lambda **kw: order.append("count") or mock.Mock(count=lambda: 2)
    with mock.patch.object(views_saved_views, "lock_makerspaces",
                           side_effect=lambda *a, **kw: order.append(("lock", kw.get("serialize"))), autospec=True), \
            mock.patch.object(views_saved_views.SavedView, "objects", rows):
        with pytest.raises(ValidationError) as caught:
            views_saved_views.check_owner_view_limit(actor, space)
    assert caught.value.detail["code"] == "limit_reached"
    assert order == [("lock", True), "count"]

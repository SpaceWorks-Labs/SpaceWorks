from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch

from apps.events import serializers_series, serializers_series_collaboration


def test_series_summary_keeps_an_empty_next_occurrence_annotation():
    series = SimpleNamespace(next_occurrence_at=None, future_occurrence_count=0, occurrences=Mock())
    serializer = serializers_series.EventSeriesSummarySerializer()

    assert serializer.get_next_occurrence_at(series) is None
    assert serializer.get_future_occurrence_count(series) == 0
    series.occurrences.filter.assert_not_called()


def test_series_next_occurrence_fallbacks_use_only_future_dates():
    now = datetime(2026, 11, 1, tzinfo=UTC)
    series = SimpleNamespace(occurrences=Mock())
    rows = series.occurrences.filter.return_value
    rows.order_by.return_value.values_list.return_value.first.return_value = None
    rows.count.return_value = 0
    with patch.object(serializers_series.timezone, "now", return_value=now):
        summary = serializers_series.EventSeriesSummarySerializer()
        inbox = serializers_series_collaboration.SeriesCollaborationInboxSerializer()
        assert summary.get_next_occurrence_at(series) is None
        assert summary.get_future_occurrence_count(series) == 0
        assert inbox.get_next_occurrence_at(SimpleNamespace(series=series)) is None

    assert [call.kwargs for call in series.occurrences.filter.call_args_list] == [
        {"status__in": ("draft", "published"), "starts_at__gte": now},
        {"status__in": ("draft", "published"), "starts_at__gte": now},
        {"status": "published", "starts_at__gte": now},
    ]

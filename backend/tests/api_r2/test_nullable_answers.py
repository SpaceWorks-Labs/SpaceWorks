"""An answer that can be null says so, or a typed client treats "nothing" as a value (wire-types)."""
import pytest
from django.urls import path
from drf_spectacular.generators import SchemaGenerator

from apps.events.views_series import EventSeriesListCreateView
from apps.events.views_series_collaboration import EventSeriesCollaborationInboxView
from apps.operations.views_report_schedules import ReportScheduleListCreateView


@pytest.mark.parametrize(("view", "component", "field"), [
    (EventSeriesListCreateView, "EventSeriesSummary", "next_occurrence_at"),
    (EventSeriesCollaborationInboxView, "SeriesCollaborationInbox", "next_occurrence_at"),
    (ReportScheduleListCreateView, "ReportDelivery", "download_url"),
])
def test_the_description_marks_the_field_nullable(view, component, field):
    schema = SchemaGenerator(patterns=[path("x/<int:makerspace_id>", view.as_view())]).get_schema(request=None, public=True)
    assert schema["components"]["schemas"][component]["properties"][field].get("nullable") is True

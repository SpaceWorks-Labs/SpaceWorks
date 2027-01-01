from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest

from apps.events.programme import analytics_extras, analytics_timeline
from apps.events.programme.analytics_serializers import EventAnalyticsExtrasSerializer, FunnelSerializer


def test_arrival_window_uses_elapsed_time_across_a_clock_change():
    start = datetime(2026, 11, 1, 4, tzinfo=UTC)
    end = datetime(2026, 11, 1, 16, 30, tzinfo=UTC)

    timeline, window = analytics_timeline.arrival_windows([start, end], ZoneInfo("America/New_York"))

    assert window == 30
    assert sum(bucket["count"] for bucket in timeline) == 2


@pytest.mark.parametrize("report", [analytics_extras.answer_charts, analytics_timeline.written_answer_counts])
def test_feedback_without_matching_questions_does_not_read_answers(report):
    with patch("apps.events.models_feedback.EventFeedbackSurvey.objects.filter") as surveys:
        survey = surveys.return_value.first.return_value
        survey.questions = [{"id": "irrelevant", "type": "rating"}]
        assert report(object()) == []

    survey.responses.only.assert_not_called()


def test_series_turnout_applies_registration_authority_before_aggregation():
    event = SimpleNamespace(series_id=3, makerspace_id=4)
    actor = object()
    with (
        patch("apps.events.models.Event.objects.filter") as events,
        patch.object(analytics_extras.event_authority, "events_for") as allowed,
    ):
        assert analytics_extras.series_turnout(event, actor=actor) == []

    allowed.assert_called_once_with(actor, "manage_registrations", events.return_value)
    events.return_value.order_by.assert_not_called()
    allowed.return_value.order_by.assert_called_once_with("starts_at", "pk")


def test_reports_preserve_both_signup_day_shapes():
    assert set(FunnelSerializer().fields["timeline"].child.fields) == {"date", "count", "previous_count"}
    assert set(EventAnalyticsExtrasSerializer().fields["signups"].child.fields) == {"day", "count"}


def test_readiness_uses_the_series_cover_unless_the_occurrence_overrides_it():
    from apps.events.programme import readiness

    event = SimpleNamespace(pk=1, series_id=2, series=SimpleNamespace(image_key="series.webp"), image_key="",
                            series_override_fields=[], starts_at=None, ends_at=None, status="draft", custom_form=None)
    with (
        patch.object(readiness.event_authority, "require"),
        patch.object(readiness.event_authority, "can", side_effect=lambda actor, event, action, **_more: action == "edit_details"),
        patch.object(readiness, "aggregate", return_value={}),
        patch.object(readiness, "readiness_providers", return_value=()),
    ):
        result = readiness.project_readiness(event, actor=object())
        assert next(item for item in result["items"] if item["code"] == "cover")["status"] == "ready"
        event.series_override_fields = ["image_key"]
        result = readiness.project_readiness(event, actor=object())
        assert next(item for item in result["items"] if item["code"] == "cover")["status"] == "missing"


@pytest.mark.django_db
def test_live_arrivals_use_the_valid_check_in_after_a_correction():
    from django.utils import timezone

    from apps.events.models_attendance import EventAttendanceCorrection, EventCheckInEvent
    from apps.events.programme.live import attendance_times
    from apps.events.programme.series_guests import project_guests
    from apps.events.models import EventRegistration
    from tests.events.programme.operations.test_live_funnel import registration
    from tests.events.staff_grant_helpers import grant_fixture

    space, manager, member, event, _ = grant_fixture("check_in")
    attendee = registration(event, member, "attended")
    now = timezone.now()
    evidence = dict(makerspace=space, event=event, registration=attendee, actor=manager, source="online")
    undone = EventCheckInEvent.objects.create(**evidence, attended_at=now)
    # The database takes a correction only at the registration's own attendance revision.
    EventRegistration.objects.filter(pk=attendee.pk).update(attendance_revision=2)
    EventAttendanceCorrection.objects.create(event=event, registration=attendee, attendance_revision=2,
                                             invalidated_through_checkin_id=undone.pk, actor=manager)
    rechecked_at = now - timedelta(minutes=20)
    EventCheckInEvent.objects.create(**evidence, attended_at=rechecked_at)

    assert list(attendance_times(event)) == [{"registration_id": attendee.pk, "at": rechecked_at}]
    identities = [{"member_id": member.pk, "registration_id": None}]
    guests = project_guests(EventRegistration.objects.filter(event=event), identities, actor=manager)
    assert guests[0]["occurrences"][0]["attended_at"] == rechecked_at

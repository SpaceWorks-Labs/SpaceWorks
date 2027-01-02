"""persona-fx-events F1/F15 against PostgreSQL: a COUNT series ends, its pass covers that many dates,
and without the membership module new events default to `accounts` and refuse `members` (decision 2150)."""

from datetime import time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.events import services, services_series
from apps.events.models import EventPassType
from apps.events.services_series_lifecycle import publish_series
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import l6_space, make_staff, verified

pytestmark = pytest.mark.django_db


def _without_membership(space):
    space.enabled_modules = [key for key in space.enabled_modules if key != "membership"]
    space.enabled_features = sorted({*space.enabled_features, "events.account_registration"})
    space.event_default_registration_audience = "members"
    space.save(update_fields=["enabled_modules", "enabled_features", "event_default_registration_audience"])
    return space


def _draft(space, staff, **extra):
    start = timezone.now() + timedelta(days=3)
    return services.create_event(makerspace=space, actor=staff, title="Open night", description="",
                                 starts_at=start, ends_at=start + timedelta(hours=2), location="",
                                 capacity=0, is_public=True, **extra)


def test_membership_off_creates_accounts_events_and_refuses_members():
    space = _without_membership(l6_space())
    staff = make_staff(space)
    assert _draft(space, staff).registration_audience == "accounts"
    with pytest.raises(ValidationError) as caught:
        _draft(space, staff, registration_audience="members")
    assert caught.value.detail["code"] == "audience_requires_membership"
    series, _rows = services_series.create_series(
        makerspace=space, actor=staff, title="Club", description="", location="", recurrence_timezone="UTC",
        dtstart_local_date=(timezone.now() + timedelta(days=1)).date(), dtstart_local_time=time(10),
        recurrence_rule="FREQ=WEEKLY;COUNT=4", duration_minutes=60)
    assert series.registration_audience == "accounts"


def test_membership_off_event_list_reports_accounts_as_the_default():
    space = _without_membership(l6_space())
    staff = make_staff(space)
    response = client_for(staff).get(reverse("admin-event-list-create", kwargs={"makerspace_id": space.pk}))
    assert response.data["default_registration_audience"] == "accounts"


def test_a_four_session_series_has_four_dates_and_its_pass_lists_them():
    space = l6_space()
    staff = make_staff(space)
    series, rows = services_series.create_series(
        makerspace=space, actor=staff, title="Four-week course", description="", location="",
        registration_audience="accounts", recurrence_timezone="UTC",
        dtstart_local_date=(timezone.now() + timedelta(days=1)).date(), dtstart_local_time=time(10),
        recurrence_rule="FREQ=WEEKLY;INTERVAL=1;COUNT=4", duration_minutes=60, is_public=True)
    assert len(rows) == 4
    publish_series(series, actor=staff)
    EventPassType.objects.create(makerspace=space, series=series, name="Course", amount=0)
    url = reverse("member-series-passes", kwargs={"makerspace_id": space.pk, "series_id": series.pk})
    covered = client_for(verified("course-buyer")).get(url).data[0]["covered_dates"]
    assert len(covered) == 4

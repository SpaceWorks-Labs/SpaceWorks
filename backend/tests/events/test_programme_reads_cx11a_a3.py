"""A3 series guests and count-only analytics; short-links is a consumer switch."""
import pytest

from tests.events.route_helpers_cx11a_a3 import (
    cycle, missing_event, model, staff_world, switches,
)

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True])
def test_series_guests_retains_exact_authorized_registration_across_events_switch(native):
    space, client, foreign, rows = staff_world(native)
    event, registration = rows["event"], rows["registration"]
    series = model("EventSeries").objects.create(makerspace=space, title="A3 series", recurrence_timezone="UTC",
        dtstart_local_date=event.starts_at.date(), dtstart_local_time=event.starts_at.time(),
        recurrence_rule="FREQ=DAILY;COUNT=1", duration_minutes=120, created_by=rows["role"].member)
    event.series, event.series_occurrence_key, event.series_revision = series, "a3-occurrence", series.revision
    event.save(update_fields=["series", "series_occurrence_key", "series_revision"])
    kwargs = {"pk": series.pk}
    def inspect(response):
        assert (response.data["count"], len(response.data["results"])) == (1, 1)
        identity = response.data["results"][0]
        assert (identity["member_id"], identity["registration_id"]) == (registration.member_id, None)
        assert [(r["event_id"], r["registration_id"], r["status"], r["name"])
                for r in identity["occurrences"]] == [(event.pk, registration.pk, "registered", registration.name)]
        assert identity["occurrences"][0]["email"] == registration.email
    cycle(space, client, "series-guests", kwargs, {}, inspect, method="get", gates=switches(),
        foreign=foreign, missing=missing_event(kwargs))


@pytest.mark.parametrize("native", [False, True])
def test_analytics_extras_retains_signup_counts_and_short_link_policy_projection(native):
    space, client, foreign, rows = staff_world(native)
    event = rows["event"]
    from apps.makerspaces.local_time import local_now
    day = local_now(space).date()
    model("EventShortLinkVisitDay").objects.create(event=event, makerspace=space, day=day, count=7)
    def inspect(response):
        data = response.data
        assert data["event_id"] == event.pk
        assert data["waitlist"] == {"ever_waitlisted": 0, "promoted": 0, "still_waiting": 0, "conversion_percent": None}
        assert (data["arrivals"], data["checkin_methods"], data["answers"], data["written_answers"], data["series"]) == ([], [], [], [], [])
        assert sum(row["count"] for row in data["signups"]) == 1
        assert [(row["day"], row["count"]) for row in data["short_link_visits"] if row["count"]] == [(day.isoformat(), 7)]
        assert rows["membership"].user.email not in str(data)
    def off_projection(response):
        if response.status_code == 200:
            assert response.data["short_link_visits"] is None
            assert sum(row["count"] for row in response.data["signups"]) == 1
    # The short-link policy hides just visit counters, keeping base analytics usable.
    cycle(space, client, "admin-analytics-extras", {"pk": event.pk}, {}, inspect, method="get",
        gates=(*switches(), ("events.short_links", (200, None))), inspect_off=off_projection,
        foreign=foreign, missing={"pk": 2147483647})

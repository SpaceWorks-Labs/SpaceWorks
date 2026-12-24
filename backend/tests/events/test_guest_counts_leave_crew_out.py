"""B03 r2 L2 (decision 2299): every number of guests that came or will come leaves crew out. PostgreSQL."""
import pytest

from apps.events.models import EventRegistration
from apps.operations.related_facts import _attendance, _registrations
from apps.operations.reports_event_analytics import build_event_funnel
from apps.operations.reports_events import build_event_attendance
from apps.operations.reports_events_programme import project_funnel
from apps.operations.reports_health import _event_rows
from tests.p2_events.helpers import account, event, registration, space

pytestmark = pytest.mark.django_db


def test_one_guest_and_one_crew_count_as_one():
    place = space("guest-counts")
    row = event(place)
    registration(row, account("gc-guest"))
    crew = registration(row, account("gc-crew"))
    EventRegistration.objects.filter(event=row).update(status="attended")
    EventRegistration.objects.filter(pk=crew.pk).update(is_crew=True)

    stages = {stage["key"]: stage["count"] for stage in project_funnel(row)["stages"]}
    assert (stages["responded"], stages["going"], stages["checked_in"]) == (1, 1, 1)
    [report] = build_event_attendance(place.pk).records
    assert (report["registrations"], report["confirmed"], report["attended"]) == (1, 1, 1)
    [cohort] = build_event_funnel(place.pk).records
    assert (cohort["registrations"], cohort["confirmed"], cohort["attended"]) == (1, 1, 1)
    [health] = _event_rows([place.pk], None)
    assert (health["events_registrations"], health["events_attended"]) == (1, 1)
    assert _attendance(row)["attended_registrations"] == 1
    assert _registrations(row)["by_status"]["attended"] == 1

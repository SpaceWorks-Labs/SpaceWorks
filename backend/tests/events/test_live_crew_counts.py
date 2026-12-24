"""B03 r2 F3 (decision 2254): going counts guests only; crew is its own number. PostgreSQL."""
import pytest

from apps.events.models import EventRegistration
from apps.events.programme.live import project_live
from apps.events.views_admin_event_detail import _annotate_registration_counts
from apps.events.models import Event
from apps.events.serializers_event_details import EventAdminSerializer
from tests.p2_events.helpers import account, event, registration, space

pytestmark = pytest.mark.django_db


def test_one_guest_and_one_crew():
    place = space("live-crew")
    row = event(place)
    registration(row, account("lc-guest"))
    crew = registration(row, account("lc-crew"))
    EventRegistration.objects.filter(pk=crew.pk).update(is_crew=True)
    live = project_live(row, actor=account("lc-root", is_superuser=True, role="superadmin"))
    assert (live["going"], live["crew"], live["checked_in"], live["crew_checked_in"]) == (1, 1, 0, 0)
    listed = _annotate_registration_counts(Event.objects.filter(pk=row.pk)).get()
    assert EventAdminSerializer().get_crew_counts(listed) == {"going": 1, "attended": 0}
    assert EventAdminSerializer().get_crew_counts(row) == {"going": 1, "attended": 0}

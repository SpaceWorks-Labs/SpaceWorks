"""B03 r4 F3/F4: crew are not event registrations in usage reports and free no seat. PostgreSQL."""
import pytest

from apps.events.models import EventRegistration
from apps.events.services_event_details import update_event
from tests.p2_events.helpers import account, event, registration, space

pytestmark = pytest.mark.django_db


def test_a_capacity_change_promotes_as_if_crew_were_not_there(django_capture_on_commit_callbacks):
    place = space("crew-places")
    row = event(place, capacity=8)
    for number in range(12):
        registration(row, account(f"cp-{number}"))
    pks = list(row.registrations.order_by("pk").values_list("pk", flat=True))
    EventRegistration.objects.filter(pk__in=pks[8:10]).update(is_crew=True)
    EventRegistration.objects.filter(pk__in=pks[10:]).update(status="waitlisted")
    root = account("cp-root", account_kind="platform", is_superuser=True, role="superadmin")

    # Through the public command: the promotion opens private answers only under its admission (decision 583).
    update_event(row, actor=root, capacity=10)

    assert row.registrations.filter(status="waitlisted").count() == 0

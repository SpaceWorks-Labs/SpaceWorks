"""B03 r4 F3/F4: crew are not event registrations in usage reports and free no seat. PostgreSQL."""
import pytest
from django.db import transaction

from apps.events.models import EventRegistration
from apps.events.ticketing_edit import _promote_waitlist
from tests.p2_events.helpers import account, event, registration, space

pytestmark = pytest.mark.django_db


def test_a_capacity_change_promotes_as_if_crew_were_not_there(django_capture_on_commit_callbacks):
    place = space("crew-places")
    row = event(place, capacity=10)
    for number in range(12):
        registration(row, account(f"cp-{number}"))
    pks = list(row.registrations.order_by("pk").values_list("pk", flat=True))
    EventRegistration.objects.filter(pk__in=pks[8:10]).update(is_crew=True)
    EventRegistration.objects.filter(pk__in=pks[10:]).update(status="waitlisted")
    root = account("cp-root", account_kind="platform", is_superuser=True, role="superadmin")

    with transaction.atomic():
        _promote_waitlist(row, root)

    assert row.registrations.filter(status="waitlisted").count() == 0

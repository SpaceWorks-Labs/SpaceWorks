"""B03 r4 F3: the platform usage report does not count crew as event registrations. PostgreSQL."""
from types import SimpleNamespace

import pytest

from apps.events.models import EventRegistration
from apps.operations.platform_scope import _platform_context_for_view
from apps.operations.reports_platform_usage import build_platform_usage
from tests.p2_events.helpers import account, event, registration, space

pytestmark = pytest.mark.django_db


def test_one_guest_and_one_crew_are_one_registration():
    place = space("crew-usage")
    row = event(place)
    registration(row, account("cu-guest"))
    crew = registration(row, account("cu-crew"))
    EventRegistration.objects.filter(pk=crew.pk).update(is_crew=True)
    root = account("cu-root", account_kind="platform", is_superuser=True, role="superadmin")

    context = _platform_context_for_view(SimpleNamespace(user=root))

    records = build_platform_usage(platform_context=context, limit=None).records

    assert [record["value"] for record in records
            if record["makerspace_id"] == place.pk and record["metric"] == "event_registrations"] == [1]

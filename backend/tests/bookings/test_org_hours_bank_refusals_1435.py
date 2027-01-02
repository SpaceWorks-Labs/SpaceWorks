"""The hours bank resolves standing and switch state before refusing a missing action."""
import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.bookings.models_organization_hours import OrganizationHoursLedger
from apps.organizations.models import Organization
from tests.accounts.account_factories import make_staff
from tests.bookings import organization_routes_cx11b_g1 as organization
from tests.bookings.route_support_cx11b_g1 import person_client, world
from tests.flows.sweep_tenancy_support_gmach import MISSING_INT
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import switch

pytestmark = pytest.mark.django_db
ROUTES = [route for route in organization.ROUTES if route.name.startswith("admin-org-hours-bank")]


@pytest.mark.parametrize("route", ROUTES, ids=lambda route: route.id)
def test_hours_bank_refusals_and_bookings_manager_access(route, monkeypatch):
    w = world(route, False)
    organization.setup(w, monkeypatch)
    event_manager = make_staff(w.tenant, username="hours-event-manager", role_slug="event_manager")
    event_staff = client_for(event_manager, w.tenant, False)
    member = person_client(w.member, w.tenant, False)
    booking_manager = make_staff(w.tenant, username="hours-booking-manager", role_slug="booking_manager")
    booking_staff = client_for(booking_manager, w.tenant, False)
    unlinked = Organization.objects.create(name="Unlinked organization", slug="hours-unlinked")
    ledger_count = OrganizationHoursLedger.objects.count()

    def send(client, **overrides):
        cache.clear()
        url = reverse(route.name, kwargs={**w.kwargs, **overrides})
        return getattr(client, route.method.lower())(url, w.body, format="json")

    def refused(client, expected, **overrides):
        response = send(client, **overrides)
        assert response_pair(response) == expected, response.data
        if route.method == "POST":
            assert OrganizationHoursLedger.objects.count() == ledger_count
        return response

    refused(event_staff, (403, "permission_denied"))
    missing = refused(event_staff, (404, "not_found"), organization_id=MISSING_INT)
    assert refused(event_staff, (404, "not_found"), organization_id=unlinked.pk).content == missing.content
    assert refused(member, (404, "not_found")).content == missing.content
    assert refused(w.foreign, (404, "not_found")).content == missing.content

    for key, code, field in (
        ("bookings", "module_disabled", "module"),
        ("bookings.organization_bookings", "feature_disabled", "feature"),
    ):
        original = switch(w.tenant, key)
        response = refused(event_staff, (404, code))
        assert response.json()[field] == key
        switch(w.tenant, key, original=original)

    response = send(booking_staff)
    assert response_pair(response) == (route.status, None), response.data

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext, override_settings
from django.urls import include, path, reverse
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts.models import User
from apps.bookings import services, views_queue
from apps.bookings.models import Booking
from apps.bookings.models_departure import BookingDepartureEvent
from apps.bookings.models_organization_hours import OrganizationHoursAllowance
from apps.organizations.governance import MANAGE_ORGANIZATION_PROFILE
from apps.organizations.models import Organization, OrganizationMakerspace, OrganizationMembership
from tests.bookings.staff_grant_helpers import client_for, grant_fixture
from tests.bookings.test_member_booking_api import list_url, setup
from tests.bookings.test_organization_booking import _world as organization_world
from tests.groupings.test_groupings_scope import World
from tests.modules.switch_matrix_object_helpers import object_world
from tests.return_helpers import authenticated_client


def test_booking_and_presence_operations_publish_summaries():
    from apps.bookings.urls_admin import urlpatterns as booking_admin_urls
    from apps.bookings.urls_integration import urlpatterns as booking_integration_urls
    from apps.bookings.urls_public import urlpatterns as booking_urls
    from apps.presence.urls import urlpatterns as presence_urls
    from apps.presence.urls_admin import urlpatterns as presence_admin_urls
    from apps.presence.urls_display import urlpatterns as display_urls

    patterns = (
        path("api/v1/public/", include(booking_urls + presence_urls)),
        path("api/v1/admin/", include(booking_admin_urls + presence_admin_urls)),
        path("api/v1/booking-integration/", include(booking_integration_urls)),
        path("api/v1/", include(display_urls)),
    )
    with override_settings(ROOT_URLCONF=patterns):
        paths = SchemaGenerator(patterns=patterns).get_schema(public=True)["paths"]
    missing = [(route, method) for route, operations in paths.items() for method, operation in operations.items()
               if method in {"get", "post", "put", "patch", "delete", "head"} and not operation.get("summary")]
    assert missing == []
    submit = paths["/api/v1/public/{makerspace_slug}/spaces/{public_token}/book/"]["post"]
    check_in = paths["/api/v1/public/{makerspace_slug}/presence-sessions"]["post"]
    assert submit["summary"] == "Request a booking"
    assert "201" in submit["responses"]
    assert check_in["summary"] == "Check in to a makerspace"
    assert "201" in check_in["responses"]


def test_departure_refuses_staff_without_the_action_before_resolving_booking(monkeypatch):
    monkeypatch.setattr(views_queue.booking_authority, "get_space", lambda *_: object())
    monkeypatch.setattr(views_queue, "staff_may_record", lambda *_: False)
    lookup = Mock()
    monkeypatch.setattr(views_queue, "get_object_or_404", lookup)

    with pytest.raises(PermissionDenied) as caught:
        views_queue.BookingDepartView().post(SimpleNamespace(user=object()), 1, 2)

    assert caught.value.status_code == 403
    assert caught.value.get_codes() == "permission_denied"
    lookup.assert_not_called()


@pytest.mark.django_db
@pytest.mark.parametrize("route", ["booking-equipment-request-products", "booking-equipment-kits"])
def test_inactive_and_missing_equipment_targets_have_the_same_refusal(route):
    tenant, manager, _, resource, _, _ = grant_fixture("manage_reservations", "audit-equipment")
    resource.is_active = False
    resource.save(update_fields=["is_active"])
    client = client_for(manager)

    def fetch(pk):
        return client.get(reverse(route, kwargs={"makerspace_id": tenant.pk, "space_id": pk}))

    hidden, missing = fetch(resource.pk), fetch(resource.pk + 10_000)
    assert (hidden.status_code, hidden.json()["code"]) == (404, "not_found")
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")
    assert hidden.json() == missing.json()


@pytest.mark.django_db
def test_organization_ledger_requires_a_bank_at_the_linked_space():
    tenant, client, _ = object_world(False)
    tenant.enabled_features = sorted(set(tenant.enabled_features) | {"bookings.organization_bookings"})
    tenant.enabled_modules = sorted(set(tenant.enabled_modules) | {"bookings"})
    tenant.save(update_fields=["enabled_features", "enabled_modules"])
    actor = User.objects.get(username="sx-real-object-manager")
    organization = Organization.objects.create(name="Partner", slug="audit-bank")
    OrganizationMakerspace.objects.create(organization=organization, makerspace=tenant, relationship="affiliate")
    OrganizationMembership.objects.create(organization=organization, user=actor,
                                           governance_actions=[MANAGE_ORGANIZATION_PROFILE])
    url = reverse("admin-organization-hours-ledger", kwargs={"pk": organization.pk, "makerspace_id": tenant.pk})

    missing = client.get(url)
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")
    OrganizationHoursAllowance.objects.create(makerspace=tenant, organization=organization)
    configured = client.get(url)
    assert configured.status_code == 200, configured.content
    assert configured.json()["results"] == []


@pytest.mark.django_db
def test_organization_booking_rechecks_the_contact_in_the_locked_service():
    _, manager, room, member, organization = organization_world("audit-org-contact", contact_in_org=False)
    start = timezone.now() + timedelta(days=3)

    with pytest.raises(ValidationError) as caught:
        services.create_booking(room, member=member, actor=manager, organization=organization,
                                starts_at=start, ends_at=start + timedelta(hours=1))

    assert caught.value.status_code == 400
    assert caught.value.get_codes() == {"contact_member_id": "invalid"}
    assert not Booking.objects.filter(space=room).exists()


@pytest.mark.django_db
def test_organization_booking_choices_omit_inactive_accounts():
    _, manager, room, member, organization = organization_world("audit-org-inactive-contact")
    member.is_active = False
    member.save(update_fields=["is_active"])
    response = client_for(manager).get(reverse("admin-space-organization-booking-choices", kwargs={"pk": room.pk}))

    assert response.status_code == 200, response.content
    assert response.json() == [{"organization_id": organization.pk, "name": organization.name, "contacts": []}]


@pytest.mark.django_db
def test_included_hours_respects_the_staff_member_scope():
    world = World()
    world.scope_lead(world.north)
    client = authenticated_client(world.lead)

    def fetch(account_id):
        return client.get(reverse("admin-member-included-hours",
                                  kwargs={"makerspace_id": world.space.pk, "user_id": account_id}))

    inside = world.members["north_novice"].user_id
    allowed = fetch(inside)
    assert allowed.status_code == 200, allowed.content
    assert allowed.json()["member_id"] == inside
    outside = fetch(world.members["kochi_novice"].user_id)
    assert (outside.status_code, outside.json()["code"]) == (404, "not_found")


@pytest.mark.django_db
def test_member_booking_page_batches_event_labels_and_departure_outcomes(monkeypatch):
    from apps.bookings import views_member

    tenant, room, member, client = setup("audit-booking-page")
    start = timezone.now() + timedelta(days=1)
    rows = [Booking.objects.create(
        space=room, member=member, name="Member", email=member.email,
        starts_at=start + timedelta(hours=index), ends_at=start + timedelta(hours=index + 1),
    ) for index in range(3)]
    BookingDepartureEvent.objects.create(makerspace=tenant, booking=rows[0], actor=member,
                                         source="staff", outcome="all_good")
    labels = Mock(return_value={rows[0].pk: {"kind": "reserved"}})
    monkeypatch.setattr(views_member, "event_labels", labels)

    with CaptureQueriesContext(connection) as queries:
        response = client.get(list_url(tenant))

    assert response.status_code == 200, response.content
    assert [row["departure_outcome"] for row in response.json()["results"]] == ["all_good", None, None]
    assert [row["hosts_event"] for row in response.json()["results"]] == [{"kind": "reserved"}, None, None]
    assert labels.call_args.args[2] == [row.pk for row in rows]
    labels.assert_called_once()
    assert sum("bookings_bookingdepartureevent" in query["sql"] for query in queries) == 1


@pytest.mark.django_db
def test_cross_space_queue_batches_departures_for_the_page():
    tenant, manager, _, room, _, member = grant_fixture("manage_reservations", "audit-queue-page")
    start = timezone.now() + timedelta(days=1)
    for index in range(3):
        Booking.objects.create(space=room, member=member, name="Member", email=member.email,
                               starts_at=start + timedelta(hours=index), ends_at=start + timedelta(hours=index + 1),
                               status="pending")
    url = reverse("admin-makerspace-booking-queue", kwargs={"makerspace_id": tenant.pk})
    client = client_for(manager)

    with CaptureQueriesContext(connection) as queries:
        response = client.get(url)

    assert response.status_code == 200, response.content
    assert len(response.json()["results"]) == 3
    assert sum("bookings_bookingdepartureevent" in query["sql"] for query in queries) == 1


@pytest.mark.django_db
def test_public_availability_reuses_the_resource_when_projecting_booker_names():
    tenant, room, member, client = setup("audit-booking-availability", is_public=True,
                                        show_public_availability=True, show_public_booker_names=True)
    start = timezone.now() + timedelta(days=1)
    def create_booking(index):
        Booking.objects.create(space=room, member=member, name="Member", email=member.email,
                               starts_at=start + timedelta(hours=index), ends_at=start + timedelta(hours=index + 1))

    url = reverse("public-space-availability", kwargs={"makerspace_slug": tenant.slug, "public_token": room.public_token})
    params = {"starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=3)).isoformat()}

    def read(expected_count):
        with CaptureQueriesContext(connection) as queries:
            response = client.get(url, params)
        assert response.status_code == 200, response.content
        assert [row["booker_name"] for row in response.json()["availability"]] == ["Member"] * expected_count
        return sum('FROM "bookings_bookablespace"' in query["sql"] for query in queries)

    create_booking(0)
    base = read(1)
    create_booking(1)
    create_booking(2)
    assert read(3) == base

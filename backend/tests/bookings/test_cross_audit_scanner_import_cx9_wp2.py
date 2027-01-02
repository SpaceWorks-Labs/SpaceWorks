"""Scanner imports cannot retain a temporary SQL refusal guard (569)."""
from datetime import timedelta
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import ModuleType

import pytest
from django.test import override_settings
from django.urls import path
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.bookings.models import Booking
from apps.bookings.models_arrival import BookingCheckInEvent
from apps.bookings.services_arrival import qr_value
from tests.bookings.route_support_cx11b_g1 import Route, world
from tests.machines.route_support_cx11b_g2 import command
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_bookings]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_scanner_imported_during_refusal_can_confirm_after_guard_exits(native):
    w = world(Route("admin-booking-arrival-confirm"), native)
    now = timezone.now()
    Booking.objects.filter(pk=w.booking.pk).update(
        starts_at=now - timedelta(minutes=5), ends_at=now + timedelta(minutes=55))
    w.booking.refresh_from_db()
    source = Path(__file__).resolve().parents[2] / "apps" / "bookings" / "views_arrival.py"
    spec = spec_from_file_location("apps.bookings._scanner_import_cx9_wp2", source)
    loaded = module_from_spec(spec)
    # A first refused request can lazily import this URL module while dispatch
    # is fenced. Keep that real guard intact, then use the newly loaded view.
    with no_domain_writes():
        spec.loader.exec_module(loaded)
    routes = ModuleType("cx9_wp2_scanner_urls")
    routes.urlpatterns = [path("api/v1/admin/spaces/<int:pk>/arrival/confirm/",
        loaded.BookingArrivalConfirmView.as_view(), name=w.route.name)]
    with override_settings(ROOT_URLCONF=routes):
        response = command(w.client, w.route.name, "post", [w.room.pk], {"credential": qr_value(w.booking)})
        assert response_pair(response) == (200, None)
        assert "no-store" in response["Cache-Control"]
        assert response.wsgi_request.sensitive_post_parameters == ("credential",)
        w.booking.refresh_from_db()
        arrived = w.booking.arrived_at
        assert response.data["arrived_at"] == arrived.isoformat().replace("+00:00", "Z")
        assert list(BookingCheckInEvent.objects.filter(booking=w.booking).values_list(
            "action", "actor_id")) == [("arrived", w.actor.pk)]
        before = list(AuditLog.objects.order_by("pk").values())
        with no_domain_writes():
            replay = command(w.client, w.route.name, "post", [w.room.pk], {"credential": qr_value(w.booking)})
        assert response_pair(replay) == (200, None)
        assert list(AuditLog.objects.order_by("pk").values()) == before
        assert AuditLog.objects.filter(makerspace=w.tenant, action="booking.arrival_confirmed").count() == 1
        assert BookingCheckInEvent.objects.filter(booking=w.booking).count() == 1

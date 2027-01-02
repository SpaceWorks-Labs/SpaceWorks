"""All fixed roles on remaining booking decisions, plus combinable role unions."""
from datetime import timedelta
from itertools import combinations

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.bookings.models import Booking
from tests.bookings.route_support_cx11b_g1 import Route, person_client, world
from tests.bookings.test_cross_audit_command_conditions_cx9_wp2 import action_body, snapshot
from tests.fixed_roles.helpers import staff_account
from tests.machines.route_support_cx11b_g2 import command
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_bookings]
ROLES = ("space_manager", "inventory_manager", "machine_manager", "event_manager", "booking_manager",
    "handover", "technician", "shop_manager", "fundraising", "member")
COMBINABLE = tuple(role for role in ROLES if role not in {"space_manager", "member"})


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("verb", ["reject", "cancel", "complete", "no-show"])
@pytest.mark.parametrize("role", ROLES)
def test_each_fixed_role_has_exact_booking_lifecycle_authority(native, verb, role):
    w = world(Route("admin-booking-" + verb), native)
    now = timezone.now()
    Booking.objects.filter(pk=w.booking.pk).update(status="pending" if verb == "reject" else "confirmed",
        starts_at=now - timedelta(hours=2), ends_at=now - timedelta(hours=1))
    actor = staff_account(w.tenant, "wp2-decision-" + role, role)
    client = person_client(actor, w.tenant, native) if role == "member" else client_for(actor, w.tenant, native)
    allowed = role in {"space_manager", "booking_manager"}
    before = snapshot()
    if allowed:
        response = command(client, w.route.name, "post", [w.booking.pk], action_body(verb))
    else:
        with no_domain_writes():
            response = command(client, w.route.name, "post", [w.booking.pk], action_body(verb))
    assert response_pair(response) == ((200, None) if allowed else (403, "permission_denied")), response.data
    w.booking.refresh_from_db()
    outcome = {"reject": "rejected", "cancel": "cancelled", "complete": "completed", "no-show": "no_show"}[verb]
    assert w.booking.status == (outcome if allowed else "pending" if verb == "reject" else "confirmed")
    action = "booking." + ("no_show_marked" if verb == "no-show" else outcome)
    assert AuditLog.objects.filter(makerspace=w.tenant, action=action, actor=actor).count() == int(allowed)
    if not allowed:
        assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("roles", list(combinations(COMBINABLE, 2)), ids=lambda roles: "+".join(roles))
def test_combined_roles_add_booking_authority_only_when_booking_manager_is_present(native, roles):
    w = world(Route("admin-booking-approve"), native)
    Booking.objects.filter(pk=w.booking.pk).update(status="pending")
    actor = staff_account(w.tenant, "wp2-union", *roles)
    client = client_for(actor, w.tenant, native)
    allowed = "booking_manager" in roles
    before = snapshot()
    if allowed:
        response = command(client, w.route.name, "post", [w.booking.pk])
    else:
        with no_domain_writes():
            response = command(client, w.route.name, "post", [w.booking.pk])
    assert response_pair(response) == ((200, None) if allowed else (403, "permission_denied")), response.data
    w.booking.refresh_from_db()
    assert w.booking.status == ("confirmed" if allowed else "pending")
    assert AuditLog.objects.filter(makerspace=w.tenant, action="booking.approved", actor=actor).count() == int(allowed)
    if not allowed:
        assert snapshot() == before

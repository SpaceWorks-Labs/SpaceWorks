"""Guest handover's machine collection: resolver, role and state censuses."""
import pytest
from django.urls import get_resolver, reverse

from apps.audit.models import AuditLog
from apps.evidence.models import EvidencePhoto
from apps.machines.models import MachineServiceRequest
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.machines.test_phase6a_direct_collect import _request
from tests.modules.switch_matrix_helpers import _walk, _methods
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_rest_support import switch
from tests.operations.route_support_cx11b_g4 import snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_guest_handover]


def collection_routes():
    return tuple(sorted(entry.name for _, entry in _walk(get_resolver().url_patterns)
                        if getattr(getattr(entry.callback, "cls", None), "operation", None) == "collect"
                        and "POST" in _methods(entry.callback)))


ROUTES = collection_routes()


def test_each_resolved_machine_collection_method_has_a_case():
    assert ROUTES == ("admin-machine-service-request-collect",)


def world(native, monkeypatch, status="completed"):
    from apps.machines.models import Machine
    space, _, borrower, _, _, _ = handout_world(native, monkeypatch)
    machine = Machine.objects.get(makerspace=space)
    row = _request(space, machine, borrower, status, "Ready — أدوات 🔧")
    return space, machine, row


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("role", ROLE_CATALOG, ids=lambda role: role.slug)
@pytest.mark.parametrize("route", ROUTES)
def test_collection_role_matrix_has_exact_receipt_and_single_audit(native, role, route, monkeypatch):
    space, machine, row = world(native, monkeypatch)
    actor = staff_account(space, "r3b-collector", role.slug, machine_types=[machine.machine_type])
    client = role_client(actor, space, native, role.slug == "member")
    before, audits = snapshot(), AuditLog.objects.count()
    photos = list(EvidencePhoto.objects.order_by("pk").values())
    url = reverse(route, args=[row.pk])
    response = client.post(url, {"collector_name": "Maker — أدوات 🔧"}, format="json")
    if role.slug not in {"space_manager", "machine_manager", "handover"}:
        assert response_pair(response) == (403, "permission_denied")
        assert snapshot() == before
        return
    assert response_pair(response) == (200, None)
    row.refresh_from_db()
    assert (row.status, row.collected_by_id, row.collected_by_name) == ("collected", actor.pk, "Maker — أدوات 🔧")
    assert row.collected_at is not None
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ["machine_service.collected"]
    assert list(EvidencePhoto.objects.order_by("pk").values()) == photos
    after = snapshot()
    again = client.post(url, {}, format="json")
    # Direct Handover's visibility is only completed rows; machine managers
    # retain their managed row and therefore receive the state conflict.
    assert response_pair(again) == ((404, "not_found") if role.slug == "handover"
                                    else (409, "service_invalid_transition"))
    assert snapshot() == after


@pytest.mark.parametrize("state", MachineServiceRequest.Status.values)
@pytest.mark.parametrize("route", ROUTES)
def test_every_collection_source_state_is_classified(state, route, monkeypatch):
    space, _, row = world(False, monkeypatch, state)
    actor = staff_account(space, "r3b-state-collector", "space_manager")
    client = role_client(actor, space, False)
    before = snapshot()
    response = client.post(reverse(route, args=[row.pk]), {}, format="json")
    if state == "completed":
        assert response_pair(response) == (200, None)
        row.refresh_from_db()
        assert row.status == "collected"
    else:
        assert response_pair(response) == (409, "service_invalid_transition")
        assert snapshot() == before


@pytest.mark.parametrize("key", ["machines", "machine_service", "request_workflow", "guest_handover", "loans.enabled"])
@pytest.mark.parametrize("route", ROUTES)
def test_collection_restores_own_modules_and_is_independent_of_loan_switches(key, route, monkeypatch):
    space, _, row = world(False, monkeypatch)
    actor = staff_account(space, "r3b-switch-collector", "space_manager")
    client = role_client(actor, space, False)
    before = snapshot()
    original = switch(space, key)
    with rolled_back():
        response = client.post(reverse(route, args=[row.pk]), {}, format="json")
        # docs/MODULES.md: `machine_service` requires no other module, so only its own switch refuses a
        # collection; with `machines` off "machines and sessions refuse" but job pickups stay served.
        if key == "machine_service":
            assert response_pair(response) == (404, "module_disabled")
            assert response.data["module"] == "machine_service"
            assert snapshot() == before
        else:
            assert response_pair(response) == (200, None)
            assert MachineServiceRequest.objects.get(pk=row.pk).status == "collected"
    switch(space, key, original=original)
    assert snapshot() == before
    assert response_pair(client.post(reverse(route, args=[row.pk]), {}, format="json")) == (200, None)
    assert MachineServiceRequest.objects.get(pk=row.pk).status == "collected"

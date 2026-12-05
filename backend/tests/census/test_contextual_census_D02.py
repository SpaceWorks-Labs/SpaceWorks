"""Round 7: contextual equipment requests replayed by operation_id.

contextual_equipment_execution._create_pending keeps one EquipmentProposalReceipt
per (makerspace, operation_id) holding the canonical intent fingerprint; the
documented replay answers 200 with the first body and ``replayed: true``
(its own creator-quota census asserts the same protocol), and a changed intent
under the same key is 409 operation_conflict. Real tenant encryption is on, as
the contextual suite requires (tests/hardware_requests/test_contextual_booking_replay.py).
"""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.hardware_requests.models import HardwareRequest
from apps.inventory.models_equipment_proposals import EquipmentProposalReceipt
from tests.census.defects_census_D02 import replay_assertion
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.encryption.conftest import enabled_encryption

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_request_workflow,
              pytest.mark.area_lending, pytest.mark.area_audit]
CASES = {
    "apps.hardware_requests.contextual_equipment_views.ContextualSelfView:POST": ("self",),
    "apps.hardware_requests.contextual_equipment_views.ContextualStaffView:POST": ("booking",),
}


def _self(monkeypatch):
    from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
    space, client, _actor, product, _issue, _returned = handout_world(False, monkeypatch)
    url = reverse("hardware_requests:contextual-request-self", args=[space.slug])
    body = {"operation_id": str(uuid4()), "items": [{"product_id": product.pk, "quantity": 1}],
            "requested_for": "Census replay"}
    return space, lambda data: client.post(url, data, format="json"), body  # noqa: E731


def _staff():
    from apps.bookings.models import Booking
    from tests.bookings.staff_grant_helpers import client_for, grant_fixture
    from tests.return_helpers import make_product
    space, _manager, delegate, resource, _grant, borrower = grant_fixture(
        "manage_reservations", slug="d02-contextual-staff")
    space.enabled_features = sorted(set(space.enabled_features or []) | {"loans.enabled"})
    space.save(update_fields=["enabled_features"])
    start = timezone.now() + timedelta(days=1)
    booking = Booking.objects.create(space=resource, member=borrower, name="Borrower", email=borrower.email,
                                     starts_at=start, ends_at=start + timedelta(hours=1))
    product = make_product(space, is_public=True)
    url = reverse("hardware_requests:contextual-request-staff", args=[space.pk])
    body = {"operation_id": str(uuid4()), "booking_id": booking.pk,
            "items": [{"product_id": product.pk, "quantity": 1}], "requested_for": "workshop"}
    # One authenticated session: client_for opens a fresh reauthentication session per call.
    client = client_for(delegate)
    return space, lambda data: client.post(url, data, format="json"), body  # noqa: E731


def _first(space, send, body):
    first = send(body)
    assert (first.status_code, first.data.get("replayed")) == (201, False), first.data
    assert EquipmentProposalReceipt.objects.filter(makerspace=space, operation_id=body["operation_id"]).count() == 1
    assert HardwareRequest.objects.filter(makerspace=space).count() == 1
    return first


@pytest.mark.parametrize("kind", ["self", "staff"])
def test_contextual_retry_replays_the_first_request(kind, monkeypatch):
    with enabled_encryption():
        space, send, body = _self(monkeypatch) if kind == "self" else _staff()
        first = _first(space, send, body)
        before = effects()
        replay = send(body)
        assert (replay.status_code, replay.data) == (200, {**first.data, "replayed": True})
        unchanged(before)


@pytest.mark.parametrize("kind", ["self", "staff"])
def test_contextual_changed_intent_under_the_same_key_is_a_typed_conflict(kind, monkeypatch):
    with enabled_encryption():
        space, send, body = _self(monkeypatch) if kind == "self" else _staff()
        _first(space, send, body)
        before = effects()
        refused = send({**body, "requested_for": "Changed purpose"})
        with replay_assertion():
            assert (refused.status_code, refused.data.get("code")) == (409, "operation_conflict")
            unchanged(before)

"""CX11B's fourteen owner routes: standing and modules precede audience/body checks."""
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.encryption import tenant_preparation
from apps.encryption.models import MakerspaceEncryptionKey
from tests.accounts.account_factories import make_staff
from tests.event_reimbursements.conftest import make_world  # noqa: F401
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.switch_matrix_object_contracts_rest import OPERATIONS
from tests.modules.test_switch_matrix_objects_ev_support import disable
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot
from tests.modules.test_switch_matrix_objects_rest_additional_support import send
from tests.modules.test_switch_matrix_objects_rest_reimbursement_support import reimbursement_world
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_event_reimbursements]
OWNER_OPERATIONS = tuple(op for op in OPERATIONS if op.target == "reimbursement" and op.name.startswith("member-"))
assert len(OWNER_OPERATIONS) == 14
PUBLIC_CONTEXT = {"member-event-reimbursement", "member-event-reimbursement-request-submit"}


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "event_reimbursements"])
@pytest.mark.parametrize("operation", OWNER_OPERATIONS, ids=lambda op: op.method + ":" + op.name)
def test_owner_route_foreign_probe_preserves_exact_gate_and_standing_contract(
        operation, native, key, make_world, monkeypatch):
    space, owner, _, url, body = reimbursement_world(operation, native, make_world, monkeypatch)
    other = live_space("audience-order-foreign-" + uuid4().hex[:12], MODULE_KEYS)
    foreign = client_for(make_staff(other, username="foreign-audience-manager"), other, native)
    public_context = not native and operation.name in PUBLIC_CONTEXT
    if public_context:
        # An ADMITTED public caller passes the gate and reaches the command body, whose own 409 refusal follows key
        # publication (published after locked admission, decisions 517/520). Pre-mint only here, so the exact
        # no-write contract measures the refusal itself; every gated case below runs keyless.
        tenant_preparation.prepare_tenant_key(space.pk)
    keys = lambda: MakerspaceEncryptionKey.objects.count()  # noqa: E731
    key_count = keys()
    expected_on = ((200, None) if operation.method == "GET" else (409, "canonical_participation_required")) \
        if public_context else ((403, "permission_denied") if native else (404, "not_found"))
    before = domain_snapshot()
    with no_domain_writes():
        enabled = send(foreign, operation, url, body)
    assert response_pair(enabled) == expected_on
    assert domain_snapshot() == before
    assert keys() == key_count  # a refusal mints no tenant data key
    switched = disable(space, key)
    with no_domain_writes():
        denied = send(foreign, operation, url, body)
        # Upload creation resolves its addressed claim UUID before disclosing switches.
        owner_body = {"claim_uuid": body["claim_uuid"]} if operation.name == "member-event-receipt-file-create" else {}
        admitted_owner = send(owner, operation, url, owner_body if operation.method != "GET" else body)
    assert response_pair(denied) == ((404, "module_disabled") if public_context else expected_on)
    if public_context:
        assert denied.data["module"] == key
    assert response_pair(admitted_owner) == (404, "module_disabled")
    assert admitted_owner.data["module"] == key
    assert domain_snapshot() == before
    assert keys() == key_count
    restore(space, *switched)
    with no_domain_writes():
        restored = send(foreign, operation, url, body)
    assert response_pair(restored) == expected_on
    assert restored.data == enabled.data
    assert domain_snapshot() == before
    assert keys() == key_count


def test_admitted_public_caller_still_gets_audience_validation_after_live_gates(make_world):
    w = make_world()
    other = live_space("audience-validation-foreign", MODULE_KEYS)
    client = client_for(make_staff(other, username="audience-validation-manager"), other, False)
    url = reverse("member-event-reimbursement", kwargs={"makerspace_id": w.space.pk, "pk": w.event.pk})
    switched = disable(w.space, "events.account_registration")
    before = domain_snapshot()
    with no_domain_writes():
        response = client.get(url)
    assert response.status_code == 400
    assert list(response.data) == ["registration_audience"]
    assert len(response.data["registration_audience"]) == 1
    assert response.data["registration_audience"][0].code == "invalid"
    assert str(response.data["registration_audience"][0]) == "Enable this event audience feature first."
    assert domain_snapshot() == before
    restore(w.space, *switched)
    with no_domain_writes():
        restored = client.get(url)
    assert response_pair(restored) == (200, None)
    assert (restored.data["request"], restored.data["award"], restored.data["claim"]) == (None, None, None)
    assert domain_snapshot() == before

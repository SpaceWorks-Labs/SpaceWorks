"""CX9 WP1: exact HTTP return refusals and forbidden review transitions (R01/R02)."""
import pytest
from django.urls import reverse

from apps.hardware_requests.models import HardwareRequest
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import send, snapshot as domain_snapshot
from tests.return_helpers import make_issued_request, return_payload

pytestmark = [pytest.mark.django_db, pytest.mark.area_lending,
              pytest.mark.area_request_workflow, pytest.mark.area_guest_handover]

RETURN_ROUTES = ["hardware_requests:request-return", "hardware_requests:guest-admin-request-return"]
INVALID_FIELDS = [
    ("remark", "missing", {"remark": ["This field is required."]}),
    ("remark", "", {"remark": ["This field may not be blank."]}),
    ("remark", "   ", {"remark": ["This field may not be blank."]}),
    ("remark", "\t\n", {"remark": ["This field may not be blank."]}),
    ("evidence_id", "missing", {"evidence_id": ["This field is required."]}),
    ("evidence_id", None, {"evidence_id": ["This field may not be null."]}),
    # A nested serializer's ListSerializer places its empty error here (D509).
    ("resolutions", [], {"resolutions": {"non_field_errors": ["This list may not be empty."]}}),
]


def snapshot():
    from apps.notifications.models import Notification
    # Envelopes/deliveries, charges/receipts, evidence and scan rows are included
    # in domain_snapshot; include the separate legacy tenant inbox as well.
    return domain_snapshot(), list(Notification.objects.order_by("pk").values())


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("route", RETURN_ROUTES)
@pytest.mark.parametrize("field,value,expected", INVALID_FIELDS)
def test_return_serializer_refusal_is_exact_and_attempts_no_write(native, route, field, value, expected, monkeypatch):
    space, client, actor, product, _, evidence = handout_world(native, monkeypatch)
    loan = make_issued_request(space, actor, [(product, 2)])
    body = return_payload(loan, evidence)
    if value == "missing":
        body.pop(field)
    else:
        body[field] = value
    before = snapshot()
    with no_domain_writes():
        response = send(client, "POST", reverse(route, args=[loan.pk]), body)
    assert response.status_code == 400
    # Decision 509: field-keyed DRF bodies stay field-keyed, without an invented code.
    assert response.data == expected
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("route", RETURN_ROUTES)
@pytest.mark.parametrize("problem,expected", [
    ("wrong_type", (400, "return_validation_error")),
    ("foreign", (400, "return_validation_error")),
    ("wrong_box", (400, "return_validation_error")),
    ("missing_upload", (409, "evidence_not_uploaded")),
])
def test_return_domain_refusal_rolls_back_every_row(native, route, problem, expected, monkeypatch):
    from tests.return_helpers import make_issue_evidence, make_return_evidence, make_space
    space, client, actor, product, _, evidence = handout_world(native, monkeypatch)
    loan = make_issued_request(space, actor, [(product, 2)])
    if problem == "wrong_type":
        evidence = make_issue_evidence(space, actor)
    elif problem == "foreign":
        evidence = make_return_evidence(make_space("wp1-foreign-photo"), actor)
    elif problem == "missing_upload":
        monkeypatch.setattr("apps.evidence.storage.finalize_upload", lambda *args: None)
    body = return_payload(loan, evidence)
    if problem == "wrong_box":
        body["box_code"] = "NOT-THE-ASSIGNED-BOX"
    before = snapshot()
    response = send(client, "POST", reverse(route, args=[loan.pk]), body)
    assert response_pair(response) == expected
    assert snapshot() == before


# Success effects for the allowed cells live in test_workflow_routes_cx11b_g4.
FORBIDDEN = [(verb, state) for verb, allowed in (
    ("accept", {"pending_approval"}), ("reject", {"pending_approval"}),
    ("return", {"issued", "partially_returned"}),
) for state in HardwareRequest.Status.values if state not in allowed]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("verb,state", FORBIDDEN)
def test_forbidden_review_and_return_states_have_exact_conflict_and_no_effect(native, verb, state, monkeypatch):
    space, client, actor, product, _, evidence = handout_world(native, monkeypatch)
    loan = make_issued_request(space, actor, [(product, 2)])
    HardwareRequest.objects.filter(pk=loan.pk).update(status=state)
    body = return_payload(loan, evidence) if verb == "return" else {"reason": "Unavailable"}
    before = snapshot()
    response = send(client, "POST", reverse(f"hardware_requests:request-{verb}", args=[loan.pk]), body)
    assert response_pair(response) == (409, "invalid_transition")
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("route", RETURN_ROUTES)
def test_return_storage_failure_is_typed_and_does_not_consume_evidence_or_stock(native, route, monkeypatch):
    from apps.evidence.storage import StorageUnavailable
    space, client, actor, product, _, evidence = handout_world(native, monkeypatch)
    loan = make_issued_request(space, actor, [(product, 2)])
    def offline(*args):
        raise StorageUnavailable("Object store offline")
    monkeypatch.setattr("apps.evidence.storage.finalize_upload", offline)
    before = snapshot()
    response = send(client, "POST", reverse(route, args=[loan.pk]), return_payload(loan, evidence))
    assert response_pair(response) == (503, "evidence_storage_unavailable")
    assert snapshot() == before

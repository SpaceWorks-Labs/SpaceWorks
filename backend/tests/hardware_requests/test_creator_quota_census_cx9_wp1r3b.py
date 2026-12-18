"""Monthly HardwareRequest quota: census of submitting and immediate-issue creators."""
import ast
from contextlib import nullcontext
from pathlib import Path
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.boxes.models import QrCode
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.hardware_requests.models import HardwareRequest
from apps.makerspaces.limit_registry import ENFORCEMENT
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.hardware_requests.test_new_states import submit
from tests.encryption.conftest import enabled_encryption
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.operations.route_support_cx11b_g4 import send, snapshot
from tests.return_helpers import make_issue_evidence, make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_request_workflow,
              pytest.mark.area_lending, pytest.mark.area_guest_handover]
ROOT = Path(__file__).resolve().parents[2] / "apps" / "hardware_requests"
CASES = {
    ("request_workflow.py", "submit_request"): "submit",
    ("direct_loan_workflow.py", "issue_direct_loan"): "direct",
    ("self_checkout_issue.py", "checkout_tool"): "self",
    ("contextual_equipment_execution.py", "_create_pending"): "contextual",
}


def entrypoints():
    found = set()
    for path in ROOT.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name != "_issued_request" and any(
                isinstance(call, ast.Call) and ast.unparse(call.func).split(".")[-1] in {"_issued_request", "submit_locked"}
                for call in ast.walk(node)
            ):
                found.add((path.name, node.name))
    return tuple(sorted(found))


ENTRIES = entrypoints()


def test_new_request_entrypoints_and_quota_enforcement_are_closed_censuses():
    assert set(ENTRIES) == set(CASES)
    assert ENFORCEMENT["hardware_requests_monthly"] == ("hardware_requests/request_workflow.py", "hardware_requests_monthly")
    # Catch a newly added raw creator even if it bypasses the existing helpers.
    raw = set()
    for path in ROOT.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and any(
                isinstance(call, ast.Call) and ast.unparse(call.func) == "HardwareRequest.objects.create"
                for call in ast.walk(node)
            ):
                raw.add((path.name, node.name))
    assert raw == {("request_submission_locked.py", "submit_locked"),
                   ("self_checkout_helpers.py", "_create_issued_request")}


def create(entry, space, client, actor, product, qr, evidence):
    if CASES[entry] == "contextual":
        return send(client, "POST", reverse("hardware_requests:contextual-request-self", args=[space.slug]), {
            "operation_id": str(uuid4()), "items": [{"product_id": product.pk, "quantity": 1}],
            "requested_for": "Counted"})
    if CASES[entry] == "submit":
        try:
            row = submit(space, actor, product, 1)
        except Exception as failure:
            response = workflow_exception_handler(failure, {})
            if response is None:
                raise
            return response
        from rest_framework.response import Response
        return Response({"id": row.pk}, status=201)
    if CASES[entry] == "direct":
        url = reverse("hardware_requests:direct-loans", args=[space.pk])
        body = {"borrower_id": actor.pk, "evidence_id": evidence.pk,
                "items": [{"product_id": product.pk, "quantity": 1}]}
    else:
        url = reverse("hardware_requests:public-tool-checkout", args=[space.slug])
        body = {"payload": qr.payload, "evidence_id": evidence.pk, "remark": "Counted"}
    return send(client, "POST", url, body)


PARAMS = [pytest.param(entry, id=CASES.get(entry, "::".join(entry))) for entry in ENTRIES]


@pytest.fixture
def encryption(entry):
    # Keep one master/search generation for both the last-slot call and its refusal.
    with enabled_encryption() if CASES[entry] == "contextual" else nullcontext():
        yield


@pytest.mark.parametrize("entry", PARAMS)
@pytest.mark.parametrize("limit", [0, 1])
@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.django_db(transaction=True)
def test_each_new_request_creator_respects_zero_and_last_monthly_slot(entry, limit, native, settings, monkeypatch, encryption):
    settings.MANAGED_PLANS_ENABLED = False
    space, client, actor, product, evidence, _ = handout_world(native, monkeypatch)
    if CASES[entry] == "contextual":
        # Tenant-key provisioning is setup, before the no-domain-write snapshot.
        from apps.encryption.tenant_preparation import prepare_tenant_key
        prepare_tenant_key(space.pk)
    space.resource_limit_overrides = {"hardware_requests_monthly": limit}
    space.save(update_fields=["resource_limit_overrides"])
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    if limit:
        accepted = create(entry, space, client, actor, product, qr, evidence)
        assert response_pair(accepted) == (201, None)
        assert HardwareRequest.objects.filter(makerspace=space).count() == 1
        evidence = make_issue_evidence(space, actor)
        # A second QR avoids confusing monthly admission with the single-QR active-loan guard.
        product = make_product(space, name="Second monthly tool", public_self_checkout_enabled=True)
        qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    before = snapshot()
    refused = create(entry, space, client, actor, product, qr, evidence)
    actual = response_pair(refused)
    assert actual == (409, "hardware_requests_monthly_quota_reached")
    assert snapshot() == before
    assert HardwareRequest.objects.filter(makerspace=space).count() == limit


@pytest.mark.parametrize("entry", [("contextual_equipment_execution.py", "_create_pending")])
@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.django_db(transaction=True)
def test_contextual_replay_at_full_quota_keeps_the_existing_request(entry, native, monkeypatch, settings, encryption):
    settings.MANAGED_PLANS_ENABLED = False
    space, client, _, product, _, _ = handout_world(native, monkeypatch)
    space.resource_limit_overrides = {"hardware_requests_monthly": 1}
    space.save(update_fields=["resource_limit_overrides"])
    url = reverse("hardware_requests:contextual-request-self", args=[space.slug])
    body = {"operation_id": str(uuid4()), "items": [{"product_id": product.pk, "quantity": 1}],
            "requested_for": "Counted"}
    first = send(client, "POST", url, body)
    assert response_pair(first) == (201, None)
    assert first.data["replayed"] is False
    before = snapshot()
    replay = send(client, "POST", url, body)
    assert response_pair(replay) == (200, None)
    assert replay.data == {**first.data, "replayed": True}
    assert snapshot() == before
    assert HardwareRequest.objects.filter(makerspace=space).count() == 1

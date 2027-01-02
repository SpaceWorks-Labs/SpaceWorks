"""Every real borrow-limit caller must enforce the saved cap at handover/intake."""
import ast
from pathlib import Path

import pytest
from django.urls import reverse

from apps.boxes.models import QrCode
from apps.hardware_requests import workflow
from apps.hardware_requests.models import HardwareRequest
from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.hardware_requests.test_creator_quota_census_cx9_wp1r3b import create
from tests.hardware_requests.test_new_states import submit
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.operations.route_support_cx11b_g4 import send, snapshot
from tests.return_helpers import make_box, make_issued_request, make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_request_workflow,
              pytest.mark.area_lending, pytest.mark.area_guest_handover]
ROOT = Path(__file__).resolve().parents[2] / "apps"
EXPECTED = {
    ("request_submission_locked.py", "submit_locked"): ("request_workflow.py", "submit_request"),
    ("direct_loan_workflow.py", "issue_direct_loan"): ("direct_loan_workflow.py", "issue_direct_loan"),
    ("self_checkout_issue.py", "checkout_tool"): ("self_checkout_issue.py", "checkout_tool"),
    ("issue_blocks.py", "_limit"): None,  # the gate `handover_workflow.issue_request` runs
}


def callers():
    found = set()
    for path in (ROOT / "hardware_requests").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and any(
                isinstance(call, ast.Call) and ast.unparse(call.func).startswith("availability.enforce_")
                and ast.unparse(call.func).endswith("borrow_limits") for call in ast.walk(node)
            ):
                found.add((path.name, node.name))
    return tuple(sorted(found))


CALLERS = callers()
CAPS = {"loan_max_active": "loan_limit", "loan_max_items": "item_limit"}


def test_borrow_limit_callers_and_policy_fields_have_no_unreviewed_member():
    assert set(CALLERS) == set(EXPECTED)
    tree = ast.parse((ROOT / "inventory/availability_loan_limits.py").read_text(encoding="utf-8"))
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_borrower_caps")
    fields = {node.attr for node in ast.walk(function) if isinstance(node, ast.Attribute)
              and isinstance(node.value, ast.Name) and node.value.id == "policy"}
    assert fields == set(CAPS)


@pytest.mark.parametrize("caller", CALLERS, ids=lambda caller: "::".join(caller))
@pytest.mark.parametrize("cap", sorted(CAPS))
@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_every_real_creator_accepts_last_allowance_and_refuses_one_more(cap, caller, native, monkeypatch):
    space, client, actor, product, evidence, _ = handout_world(native, monkeypatch)
    prior = make_issued_request(space, actor, [(make_product(space, name="Already borrowed"), 1)])
    HardwareRequest.objects.filter(pk=prior.pk).update(requester=actor, requester_username=actor.username)
    policy, _ = MakerspaceLoanPolicy.objects.update_or_create(makerspace=space, defaults={
        "loan_max_active": 0, "loan_max_items": 0})
    if EXPECTED[caller] is None:
        pending = submit(space, actor, product, 1)
        reviewed = workflow.accept_request(actor, pending)
        reviewed = workflow.assign_box(actor, reviewed, make_box(space).code)
        url = reverse("hardware_requests:request-issue", args=[reviewed.pk])
        call = lambda: send(client, "POST", url, {"evidence_id": evidence.pk})
        status = 200
    else:
        qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
        call = lambda: create(EXPECTED[caller], space, client, actor, product, qr, evidence)
        status = 201
    setattr(policy, cap, 2)
    policy.save(update_fields=[cap])
    count = HardwareRequest.objects.count()
    with rolled_back():
        response = call()
        assert response_pair(response) == (status, None)
        assert HardwareRequest.objects.count() == count + (0 if EXPECTED[caller] is None else 1)
        product.refresh_from_db()
        assert product.issued_quantity == (0 if EXPECTED[caller] == ("request_workflow.py", "submit_request") else 1)
    setattr(policy, cap, 1)
    policy.save(update_fields=[cap])
    before = snapshot()
    response = call()
    assert response_pair(response) == (400, CAPS[cap])
    assert snapshot() == before

"""Direct handout and return replay preserve physical stock and evidence."""
import json
from hashlib import sha256

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.hardware_requests.direct_loan_workflow import issue_direct_loan
from apps.hardware_requests.models import PublicToolLoan, ReturnEvent
from tests.census.adapters.d02_replay import prepare_replay, world_for
from tests.census.adapters.d02_telemetry import for_request
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.census.inventory_census_D07 import answer
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_lending, pytest.mark.area_audit]
CASES = (
    "apps.hardware_requests.direct_loan_views.DirectLoanListCreateView:POST",
    "apps.hardware_requests.direct_loan_views.DirectLoanReturnView:POST",
)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_direct_issue_replays_one_loan_and_rejects_changed_quantity(transport, monkeypatch):
    space, _, actor, product, evidence, _ = handout_world(False, monkeypatch)
    world = world_for(space, actor, product=product, evidence=evidence)
    path = reverse("hardware_requests:direct-loans", args=[space.pk])
    request = prepare_replay(world, path, transport=transport, values={
        "borrower_id": actor.pk, "evidence_id": evidence.pk, "remark": "Inspected at issue",
        "items": [{"product_id": product.pk, "quantity": 2}],
    })
    request.telemetry = for_request(world, path, request.prepared.world.native_grant)
    different = request.changed({("items", 0, "quantity"): 3})
    assert different.headers == request.headers
    key = request.headers["HTTP_IDEMPOTENCY_KEY"]
    loans = PublicToolLoan.objects.filter(makerspace=space, requester=actor, source="admin_direct")
    assert not loans.exists()

    first = request.send()
    assert answer(first) == (201, None), first.data
    loan = loans.get()
    assert (first.data["id"], first.data["request_id"], first.data["status"]) == (loan.pk, loan.request_id, "checked_out")
    assert loan.request.issue_evidence_id == evidence.pk
    identity = json.dumps(["direct_handout", actor.pk, key], separators=(",", ":"))
    assert loan.request.submission_key_fingerprint == sha256(identity.encode()).hexdigest()
    product.refresh_from_db()
    evidence.refresh_from_db()
    assert (product.available_quantity, product.issued_quantity, evidence.consumption_state) == (8, 2, "consumed")
    audits = AuditLog.objects.filter(makerspace=space, actor=actor, action="admin_direct.checked_out",
                                     target_id=str(product.pk), meta__request_id=loan.request_id)
    receipt = audits.get()
    assert (receipt.meta["loan_id"], receipt.meta["quantity"], receipt.meta["source"]) == (loan.pk, 2, "admin_direct")

    before = request.effects()
    replay = request.send()
    assert answer(replay) == (201, None) and replay.data == first.data
    conflict = different.send()
    assert answer(conflict) == (409, "idempotency_key_reused"), conflict.data
    assert loans.get().pk == loan.pk and audits.get().pk == receipt.pk
    unchanged(before)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_direct_return_replays_one_receipt_and_rejects_changed_notes(transport, monkeypatch):
    space, _, actor, product, issue, evidence = handout_world(False, monkeypatch)
    loan = issue_direct_loan(space, actor, borrower=actor, evidence_id=issue.pk, remark="Inspected at issue",
                              qr_payloads=[], items=[{"product_id": product.pk, "quantity": 2}])
    world = world_for(space, actor, loan=loan, evidence=evidence)
    path = reverse("hardware_requests:direct-loan-return", args=[loan.pk])
    request = prepare_replay(world, path, transport=transport, values={
        "evidence_id": evidence.pk, "notes": "Two items returned",
        "resolutions": [{"item_id": loan.request.items.get().pk, "returned": 2}],
    })
    request.telemetry = for_request(world, path, request.prepared.world.native_grant)
    different = request.changed({"notes": "Items returned with wear"})
    assert different.headers == request.headers
    key = request.headers["HTTP_IDEMPOTENCY_KEY"]
    receipts = ReturnEvent.objects.filter(makerspace=space, request=loan.request, actor=actor)
    assert not receipts.exists()

    first = request.send()
    assert answer(first) == (200, None), first.data
    receipt = receipts.get()
    assert (receipt.evidence_id, receipt.remark, receipt.direct_operation_key) == (
        evidence.pk, "Two items returned", sha256(key.encode()).hexdigest(),
    )
    loan.refresh_from_db()
    product.refresh_from_db()
    evidence.refresh_from_db()
    assert (loan.status, loan.return_evidence_id) == ("returned", evidence.pk)
    assert (first.data["id"], first.data["status"], first.data["return_evidence_id"]) == (loan.pk, "returned", evidence.pk)
    assert (product.available_quantity, product.issued_quantity, evidence.consumption_state) == (10, 0, "consumed")

    before = request.effects()
    replay = request.send()
    assert answer(replay) == (200, None) and replay.data == first.data
    conflict = different.send()
    assert answer(conflict) == (409, "invalid_transition"), conflict.data
    assert receipts.get().pk == receipt.pk
    unchanged(before)

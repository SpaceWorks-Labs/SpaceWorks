"""Damaged return evidence precedes the natural return-line repair handoff key."""
import pytest
from django.urls import reverse
from rest_framework.fields import DateTimeField

from apps.audit.models import AuditLog
from apps.evidence.storage import EvidenceValidationResult
from apps.hardware_requests import workflow
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem, RequesterAccountability
from apps.maintenance.models import IssueReport
from tests.census.adapters.d02_http import request
from tests.census.defects_census_D02 import ReplayMismatch, replay_assertion
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, replay_world  # noqa: F401
from tests.return_helpers import make_issue_evidence, make_return_evidence

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_maintenance,
              pytest.mark.area_request_workflow, pytest.mark.area_audit]
CASES = {"apps.maintenance.repairs.views_loan_handoff.LoanRepairsView:POST": ("same", "changed")}


def _handoff(world, monkeypatch):
    monkeypatch.setattr("apps.evidence.storage.finalize_upload",
        lambda evidence, max_bytes: EvidenceValidationResult(size=123, content_type="image/png"))
    loan = HardwareRequest.objects.create(makerspace=world.space, requester=world.actor,
        requester_username=world.actor.username, status=HardwareRequest.Status.PENDING_APPROVAL)
    HardwareRequestItem.objects.create(request=loan, product=world.objects["product"], requested_quantity=1)
    loan = workflow.accept_request(world.actor, loan)
    box = world.objects["box"]
    loan = workflow.assign_box(world.actor, loan, box.code)
    issued = make_issue_evidence(world.space, world.actor)
    loan = workflow.issue_request(world.actor, loan, issued.pk, "D02 physical handover")
    evidence = make_return_evidence(world.space, world.actor)
    item = loan.items.get()
    workflow.return_items(world.actor, loan, evidence.pk, "Cracked tip", box.code,
                          [{"item_id": item.pk, "returned": 0, "damaged": 1, "missing": 0}])
    line = RequesterAccountability.objects.get(request=loan)
    command = request(world, reverse("admin-loan-repairs", kwargs={
        "makerspace_id": world.space.pk, "request_id": loan.pk}),
        values={"accountability_id": line.pk, "note": "Inspect the cracked tip"})
    different = command.changed({"note": "Inspect the heating element"})
    first = command.send()
    assert (first.status_code, first.data.get("code"), first.data.get("created")) == (201, None, True), first.data
    issue = IssueReport.objects.get(pk=first.data["issue_id"], return_line=line)
    assert (issue.loan_id, issue.product_id, issue.state) == (loan.pk, world.objects["product"].pk, "triaged")
    work, product = issue.work_order, world.objects["product"]
    stamp = DateTimeField().to_representation
    title = "Damaged on return: " + product.name
    description = ("Returned damaged on loan #{0} (1 x {1}).\nReturn remark: Cracked tip\n"
                   "Inspect the cracked tip").format(loan.pk, product.name)
    assert first.data == {"created": True, "issue_id": issue.pk, "line": {
        "accountability_id": line.pk, "request_item_id": item.pk, "product_name": product.name,
        "quantity": 1, "asset_id": None, "asset_tag": "", "remark": "Cracked tip", "evidence_id": evidence.pk,
        "handed_off": True, "issue": {"id": issue.pk, "state": "triaged", "title": title,
            "priority": "normal", "quote_state": "none", "quote_amount": None, "quote_currency": "",
            "payout_entry_id": None, "payout_amount": None, "payout_currency": "", "parts": [], "to_buy_items": [],
            "created_at": stamp(issue.created_at), "fixed_at": None, "closed_at": None, "work_order": {
                "id": work.pk, "subject_type": "inventory_product", "subject_id": product.pk,
                "subject_label": product.name, "title": title, "description": description, "priority": "normal",
                "status": "open", "takes_machine_down": False, "due_on": None, "assignee_id": None,
                "resolution": "", "schedule_id": None, "log_id": None, "created_at": stamp(work.created_at),
                "updated_at": stamp(work.updated_at), "started_at": None, "closed_at": None}}}}
    assert AuditLog.objects.filter(makerspace=world.space, action="repair.loan_handoff").count() == 1
    return command, different, first


def test_loan_repair_identical_retry_returns_the_first_issue_without_more_effects(replay_world, monkeypatch):
    command, _different, first = _handoff(replay_world, monkeypatch)
    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data) == (200, {**first.data, "created": False})
    unchanged(before)


@pytest.mark.xfail(strict=True, raises=ReplayMismatch,
                   reason="CENSUS-D02-16: a different handoff note is silently discarded under the return-line key")
def test_loan_repair_changed_note_under_the_same_line_is_a_typed_conflict(replay_world, monkeypatch):
    command, different, first = _handoff(replay_world, monkeypatch)
    assert first.status_code == 201
    before = command.effects()
    refused = different.send()
    with replay_assertion():
        assert (refused.status_code, refused.data.get("code")) == (409, "operation_conflict")
        unchanged(before)

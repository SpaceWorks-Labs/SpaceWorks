"""Damaged return evidence precedes the natural return-line repair handoff key."""
import pytest
from django.db import transaction
from django.urls import reverse
from rest_framework.fields import DateTimeField

from apps.audit.models import AuditLog
from apps.core.lock_order import lock_makerspace
from apps.evidence.storage import EvidenceValidationResult
from apps.hardware_requests import workflow
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem, RequesterAccountability
from apps.maintenance.models import IssueReport
from apps.maintenance.repairs import loan_handoff, services_issues
from tests.census.adapters.d02_http import request
from tests.census.adapters.d02_replay import world_for
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, replay_world  # noqa: F401
from tests.return_helpers import check_in_borrower, make_issue_evidence, make_member, make_return_evidence

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_maintenance,
              pytest.mark.area_request_workflow, pytest.mark.area_audit]
CASES = {"apps.maintenance.repairs.views_loan_handoff.LoanRepairsView:POST": ("same", "changed")}


def _damaged_return(world, monkeypatch, *, tracked_asset=None, asset_qr=None):
    monkeypatch.setattr("apps.evidence.storage.finalize_upload",
        lambda evidence, max_bytes: EvidenceValidationResult(size=123, content_type="image/png"))
    loan = HardwareRequest.objects.create(makerspace=world.space, requester=world.actor,
        requester_username=world.actor.username, status=HardwareRequest.Status.PENDING_APPROVAL)
    HardwareRequestItem.objects.create(request=loan, product=world.objects["product"], requested_quantity=1)
    loan = workflow.accept_request(world.actor, loan)
    box = world.objects["box"]
    loan = workflow.assign_box(world.actor, loan, box.code)
    check_in_borrower(world.space, world.actor)
    issued = make_issue_evidence(world.space, world.actor)
    loan = workflow.issue_request(world.actor, loan, issued.pk, "D02 physical handover",
                                  asset_qr_payloads=[asset_qr.payload] if asset_qr else None)
    evidence = make_return_evidence(world.space, world.actor)
    item = loan.items.get()
    resolution = {"item_id": item.pk, "returned": 0, "damaged": 1, "missing": 0}
    if tracked_asset is not None:
        resolution["assets"] = [{"asset_id": tracked_asset.pk, "outcome": "damaged", "qr_payload": asset_qr.payload}]
    workflow.return_items(world.actor, loan, evidence.pk, "Cracked tip", box.code, [resolution])
    line = RequesterAccountability.objects.get(request=loan)
    command = request(world, reverse("admin-loan-repairs", kwargs={
        "makerspace_id": world.space.pk, "request_id": loan.pk}),
        values={"accountability_id": line.pk, "note": "Inspect the cracked tip"})
    return command, loan, line, item, evidence


def _handoff(world, monkeypatch):
    command, loan, line, item, evidence = _damaged_return(world, monkeypatch)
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


def test_loan_repair_changed_note_under_the_same_line_is_a_typed_conflict(replay_world, monkeypatch):
    command, different, first = _handoff(replay_world, monkeypatch)
    assert first.status_code == 201
    before = command.effects()
    refused = different.send()
    assert (refused.status_code, refused.data.get("code")) == (409, "operation_conflict")
    unchanged(before)


def test_loan_repair_note_replay_is_opaque_to_a_non_author_reviewer(replay_world, monkeypatch):
    command, _, first = _handoff(replay_world, monkeypatch)
    reviewer = make_member("d02-loan-reviewer", replay_world.space, membership_role="inventory_manager")
    # Fixed roles pair the two actions today. Reproduce the supported narrower
    # reviewer surface while retaining real request authorization and transport.
    is_manager = loan_handoff.is_manager
    monkeypatch.setattr(loan_handoff, "is_manager", lambda actor, space: actor.pk != reviewer.pk
                        and is_manager(actor, space))
    review_world = world_for(replay_world.space, reviewer)
    same = request(review_world, command.prepared.url, values=command.body)
    different = same.changed({"note": "A different guess"})
    expected = {**first.data, "created": False, "line": {**first.data["line"], "issue": None}}
    audit_ids = list(AuditLog.objects.order_by("pk").values_list("pk", flat=True))
    response = same.send()
    assert (response.status_code, response.data) == (200, expected)
    assert list(AuditLog.objects.order_by("pk").values_list("pk", flat=True)) == audit_ids
    before = same.effects()
    for retry in (same, different):
        response = retry.send()
        assert (response.status_code, response.data) == (200, expected)
        unchanged(before)


def test_loan_repair_retry_keeps_the_original_issue_and_work_order_after_repair(replay_world, monkeypatch):
    command, _, first = _handoff(replay_world, monkeypatch)
    issue = IssueReport.objects.get(pk=first.data["issue_id"])
    done = services_issues.fix(replay_world.actor, issue, resolution="Replaced the cracked tip.")
    done.refresh_from_db()
    assert (done.state, done.work_order.status) == ("fixed", "done")
    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data) == (200, {**first.data, "created": False})
    unchanged(before)

    monkeypatch.setattr(loan_handoff, "is_manager", lambda actor, space: False)
    refused = command.changed({"note": "A different note"}).send()
    assert (refused.status_code, refused.data.get("code")) == (409, "operation_conflict")
    retry = command.send()
    assert (retry.status_code, retry.data) == (
        200, {**first.data, "created": False, "line": {**first.data["line"], "issue": None}})
    unchanged(before)


def test_loan_repair_retry_keeps_both_original_labels_after_renaming_the_product(replay_world, monkeypatch):
    command, _, first = _handoff(replay_world, monkeypatch)
    product = replay_world.objects["product"]
    original = product.name
    assert (first.data["line"]["product_name"], first.data["line"]["issue"]["work_order"]["subject_label"]) == (
        original, original)
    product.name = "Renamed after the handoff"
    product.save(update_fields=["name"])
    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data.get("code"), retry.data) == (200, None, {**first.data, "created": False})
    unchanged(before)


def test_loan_repair_recovers_an_ip_shaped_product_name_from_the_opening_description(replay_world, monkeypatch):
    product = replay_world.objects["product"]
    product.name = "192.0.2.10"
    product.save(update_fields=["name"])
    command, _, first = _handoff(replay_world, monkeypatch)
    assert (first.data["line"]["product_name"], first.data["line"]["issue"]["work_order"]["subject_label"]) == (
        "192.0.2.10", "192.0.2.10")
    issue = IssueReport.objects.get(pk=first.data["issue_id"])
    assert issue.description.splitlines()[0] == f"Returned damaged on loan #{issue.loan_id} (1 x 192.0.2.10)."
    audit = AuditLog.objects.get(makerspace=replay_world.space, action="repair.loan_handoff")
    assert {"product_name", "asset_tag", "subject_label"}.isdisjoint(audit.meta)
    product.name = "New printer name"
    product.save(update_fields=["name"])
    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data.get("code"), retry.data) == (200, None, {**first.data, "created": False})
    unchanged(before)


@pytest.mark.parametrize("name", ["Soldering iron\nStation 2", "Soldering iron).\nStation 2"])
def test_loan_repair_recovers_a_multiline_product_name_from_the_opening_description(replay_world, monkeypatch, name):
    product = replay_world.objects["product"]
    product.name = name
    product.save(update_fields=["name"])
    command, _, first = _handoff(replay_world, monkeypatch)
    line = first.data["line"]
    assert (line["product_name"], line["issue"]["work_order"]["subject_label"]) == (name, name)
    product.name = "Renamed after the handoff"
    product.save(update_fields=["name"])
    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data.get("code"), retry.data) == (200, None, {**first.data, "created": False})
    unchanged(before)


@pytest.mark.parametrize("source", ["new-handoff", "original-handoff", "audit-label-handoff"])
def test_tracked_unit_handoff_uses_only_recoverable_opening_labels(replay_world, monkeypatch, source):
    from apps.audit.services import record
    from apps.boxes.models import QrCode
    from apps.inventory.models import InventoryAsset, TrackingMode
    from apps.maintenance import work_orders
    from apps.maintenance.models import IssueEvent

    world = replay_world
    product = world.objects["product"]
    original_name = product.name
    product.tracking_mode = TrackingMode.INDIVIDUAL
    product.total_quantity = product.available_quantity = 1
    product.save(update_fields=["tracking_mode", "total_quantity", "available_quantity"])
    original_tag = "unit-owner@example.test" if source == "new-handoff" else "UNIT-D02"
    asset = InventoryAsset.objects.create(makerspace=world.space, product=product, asset_tag=original_tag)
    qr = QrCode.objects.create(makerspace=world.space, target_type="asset", target_id=asset.pk)
    command, loan, line, item, evidence = _damaged_return(world, monkeypatch, tracked_asset=asset, asset_qr=qr)
    assert loan_handoff.damaged_asset(line).pk == asset.pk

    description = (f"Returned damaged on loan #{loan.pk} (1 x {original_name}).\n"
                   f"Return remark: Cracked tip\n{command.body['note']}")
    if source == "new-handoff":
        first = command.send()
        assert (first.status_code, first.data.get("code"), first.data["created"]) == (201, None, True)
        issue = IssueReport.objects.get(pk=first.data["issue_id"], return_line=line)
        order = issue.work_order
        # A new handoff stores no extra copy of the tag, even if it looks like an email.
        audit = AuditLog.objects.get(makerspace=world.space, action="repair.loan_handoff")
        assert {"product_name", "asset_tag", "subject_label"}.isdisjoint(audit.meta)
        assert original_tag not in str(audit.meta)
        assert original_tag not in str(IssueEvent.objects.values().get(issue=issue, kind="triaged"))
        assert (first.data["line"]["asset_tag"], first.data["line"]["issue"]["work_order"]["subject_label"]) == ("", "")
    else:
        # Build pre-upgrade history without calling the current handoff writer.
        title = f"Damaged on return: {original_name}"
        order = work_orders.create_work_order(world.actor, world.space, subject_type="inventory_asset",
            subject=asset, title=title, description=description, authorized=True)
        issue = IssueReport.objects.create(makerspace=world.space, area="inventory", subject_type="inventory_asset",
            source="loan", loan=loan, return_line=line, product=product, asset=asset, title=title,
            description=description, state="triaged", work_order=order)
        IssueEvent.objects.create(issue=issue, kind="triaged", actor=world.actor, note=command.body["note"])
        meta = {
            "request_id": loan.pk, "accountability_id": line.pk, "evidence_id": evidence.pk, "work_order_id": order.pk,
            "subject_type": "inventory_asset", "by_reviewer": False}
        if source == "audit-label-handoff":
            meta.update(product_name=original_name, asset_tag=original_tag, subject_label=original_tag)
        record(world.actor, "repair.loan_handoff", makerspace=world.space, target=issue, meta=meta)
        # Legacy fixtures have no opening HTTP call to seed this browser session's telemetry.
        # Use the read surface so the first POST still exercises replay of the manufactured history.
        projection = command.telemetry.send(lambda: world.clients["browser"].get(command.prepared.url))
        assert (projection.status_code, projection.data.get("code"), projection.data.get("request_id")) == (
            200, None, loan.pk)

    product.name = "Renamed tracked product"
    product.save(update_fields=["name"])
    asset.asset_tag = "RENAMED-UNIT-D02"
    asset.save(update_fields=["asset_tag"])
    before = command.effects()
    retry = command.send()
    assert (retry.status_code, retry.data.get("code"), retry.data["created"], retry.data["issue_id"]) == (
        200, None, False, issue.pk)
    returned_line = retry.data["line"]
    # Blank is the acknowledgement value when no historical tag was retained.
    expected_tag = original_tag if source == "audit-label-handoff" else ""
    assert (returned_line["request_item_id"], returned_line["product_name"], returned_line["asset_id"],
            returned_line["asset_tag"]) == (item.pk, original_name, asset.pk, expected_tag)
    work = returned_line["issue"]["work_order"]
    assert (work["id"], work["subject_type"], work["subject_label"], work["description"]) == (
        order.pk, "inventory_asset", expected_tag, description)
    if source == "new-handoff":
        assert retry.data == {**first.data, "created": False}
    unchanged(before)


def test_loan_repair_retry_rechecks_the_capability_after_the_view_admits_it(replay_world, monkeypatch):
    from apps.makerspaces.models import Makerspace
    from tests.maintenance.l16_helpers import switch

    command, _, _first = _handoff(replay_world, monkeypatch)
    hand_off = loan_handoff.hand_off
    before = None

    def switch_off_before_handoff(actor, stale_space, *args, **kwargs):
        nonlocal before
        assert "inventory.repairs" in stale_space.enabled_features
        with transaction.atomic():  # the switch writes the space, so it is admitted like the settings screen
            switch(lock_makerspace(stale_space.pk, role="write"), off=("inventory.repairs",))
        before = command.effects()
        return hand_off(actor, stale_space, *args, **kwargs)

    with monkeypatch.context() as scoped:
        scoped.setattr(loan_handoff, "hand_off", switch_off_before_handoff)
        refused = command.send()
    assert before is not None
    assert (refused.status_code, refused.data.get("code")) == (404, "capability_disabled")
    unchanged(before)
    before = command.effects()
    disabled = command.send()
    assert (disabled.status_code, disabled.data.get("code"), disabled.content) == (
        404, "capability_disabled", refused.content)
    unchanged(before)

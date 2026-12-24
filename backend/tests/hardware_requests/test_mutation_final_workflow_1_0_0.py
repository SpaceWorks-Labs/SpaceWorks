"""Release 1.0.0 mutation pins for reviewed issue and return workflows."""

import re
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.boxes.models import BoxScan, QrScanEvent
from apps.evidence import storage
from apps.hardware_requests import handover_workflow, workflow
from apps.hardware_requests.handover_issue_helpers import prepare_issue, validate_broken_rejects
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItemAsset, ReturnEvent
from apps.hardware_requests.workflow_errors import InvalidTransition, RequestValidationError
from apps.inventory import availability
from apps.inventory.models import InventoryAsset, TrackingMode
from apps.makerspaces.models import Makerspace
from tests.hardware_requests.test_handover_mutation_pins_0120 import issuable
from tests.kit_helpers import PRODUCT_KEY, issue_kit, kit_setup, return_kit
from tests.return_helpers import (
    make_accepted_request,
    make_box,
    make_issued_request,
    make_member,
    make_product,
    make_return_evidence,
    make_space,
    return_payload,
)
from tests.test_serialized_handout import make_asset, make_asset_qr, setup_individual_issue

pytestmark = pytest.mark.django_db


@pytest.fixture
def stored_photo(monkeypatch):
    finalized = storage.EvidenceValidationResult(size=123, content_type="image/png")
    monkeypatch.setattr(storage, "finalize_upload", lambda evidence, limit: finalized)


def assert_audit_row(action, space, target, actor, meta):
    rows = AuditLog.objects.filter(
        action=action, target_type=target._meta.label_lower, target_id=str(target.pk),
    ).values_list("makerspace_id", "actor_id", "meta")
    assert list(rows) == [(space.pk, actor.pk, meta)]


def assert_makerspace_locked(captured, makerspace_id, expected=1):
    table = connection.ops.quote_name(Makerspace._meta.db_table)
    where_pk = rf'\bFROM {re.escape(table)}\s+WHERE\s+\(?{re.escape(table)}\."id"\s*=\s*{makerspace_id}\b'
    # The request join and the evidence storage lock must not satisfy this check.
    locks = [
        query["sql"] for query in captured.captured_queries
        if query["sql"].startswith("SELECT ")
        and query["sql"].endswith(" FOR UPDATE")
        and re.search(where_pk, query["sql"]) is not None
    ]
    assert len(locks) == expected


def test_broken_rejects_enforce_quantity_boundary_and_tracking_mode():
    space = make_space("mf-broken")
    quantity = make_product(space, tracking_mode=TrackingMode.QUANTITY)
    individual = make_product(space, "Individual", tracking_mode=TrackingMode.INDIVIDUAL)
    quantity_request = make_accepted_request(space, quantity, 2)
    individual_request = make_accepted_request(space, individual, 2)
    quantity_item = quantity_request.items.get()
    individual_item = individual_request.items.get()

    assert validate_broken_rejects(quantity_request, {
        quantity_item.pk: (quantity_item.accepted_quantity, "needs_fix"),
    }) is None
    with pytest.raises(RequestValidationError) as over_accepted:
        validate_broken_rejects(quantity_request, {
            quantity_item.pk: (quantity_item.accepted_quantity + 1, "needs_fix"),
        })
    assert type(over_accepted.value) is RequestValidationError
    assert str(over_accepted.value) == "Cannot reject more units as broken than were accepted."

    asset = make_asset(space, individual)
    qr = make_asset_qr(space, asset)
    lines, rejected, meta, transitions = prepare_issue(
        individual_request, [{"asset_qr_payload": qr.payload, "disposition": "damaged"}], {},
    )
    assert lines[0]["issued"] == 1
    assert rejected[individual_item.pk] == {"damaged": 1}
    assert meta == [{"item_id": individual_item.pk, "asset_id": asset.pk, "qr_id": qr.pk,
                     "quantity": 1, "disposition": "damaged"}]
    assert transitions == [(individual_item, qr, asset, InventoryAsset.Status.DAMAGED)]


def test_issue_refuses_the_same_asset_qr_twice_without_changing_assets(stored_photo):
    space, staff, product, request, evidence = setup_individual_issue("mf-repeat-qr", quantity=2)
    assets = [make_asset(space, product), make_asset(space, product)]
    qr = make_asset_qr(space, assets[0])
    audit_count = AuditLog.objects.count()

    with pytest.raises(InvalidTransition) as duplicate:
        workflow.issue_request(staff, request, evidence.pk, asset_qr_payloads=[qr.payload, qr.payload])

    assert type(duplicate.value) is InvalidTransition
    assert str(duplicate.value) == "The same QR code was scanned more than once."
    for asset in assets:
        asset.refresh_from_db()
        assert asset.status == InventoryAsset.Status.AVAILABLE
    request.refresh_from_db()
    assert request.status == HardwareRequest.Status.ACCEPTED
    assert request.items.get().asset_links.count() == 0
    assert QrScanEvent.objects.filter(request=request).count() == 0
    assert AuditLog.objects.count() == audit_count


def test_serialized_issue_audits_each_asset_with_its_request_item_and_qr(stored_photo):
    space, staff, product, request, evidence = setup_individual_issue("mf-asset-audit", quantity=2)
    assets = [make_asset(space, product), make_asset(space, product)]
    qrs = [make_asset_qr(space, asset) for asset in assets]
    item = request.items.get()

    issued = workflow.issue_request(staff, request, evidence.pk, asset_qr_payloads=[qr.payload for qr in qrs])

    assert type(issued) is HardwareRequest
    assert (issued.pk, issued.status) == (request.pk, HardwareRequest.Status.ISSUED)
    for asset, qr in zip(assets, qrs, strict=True):
        asset.refresh_from_db()
        assert asset.status == InventoryAsset.Status.ISSUED
        assert_audit_row("asset.issued", space, asset, staff, {
            "request_id": issued.pk, "request_item_id": item.pk, "qr_id": qr.pk,
        })


@pytest.mark.parametrize("disposition, expected", [
    ({"disposition": availability.REJECT_REMOVE}, (1, availability.REJECT_REMOVE)),
    ({}, (1, availability.REJECT_NEEDS_FIX)),
], ids=["scrap", "default"])
def test_issue_passes_only_positive_broken_rejects_to_availability(stored_photo, disposition, expected):
    _, staff, product, _, request, evidence = issuable("mf-reject-parse", quantity=2)
    item = request.items.get()
    omitted, zero, negative = [request.items.create(product=product, requested_quantity=1) for _ in range(3)]
    entries = [
        {"item_id": item.pk, "broken": 1, **disposition},
        {"item_id": omitted.pk},
        {"item_id": zero.pk, "broken": 0},
        {"item_id": negative.pk, "broken": -3},
    ]
    with patch.object(handover_workflow.availability, "issue_items", wraps=availability.issue_items) as issue:
        issued = workflow.issue_request(staff, request, evidence.pk, rejects=entries)

    # fx-b moved issue_items to explicit lines; the pin stays: only the positive reject reaches availability.
    (call,) = issue.call_args_list
    assert call.args == (issued,)
    assert {key: dict(value) for key, value in call.kwargs["rejections"].items()} == {item.pk: {expected[1]: expected[0]}}
    assert type(issued) is HardwareRequest
    assert (issued.pk, issued.status) == (request.pk, HardwareRequest.Status.ISSUED)
    item.refresh_from_db()
    assert item.issued_quantity == 1


def test_assign_box_locks_request_makerspace():
    space = make_space("mf-assign-lock")
    staff = make_member("mf-assign-lock-sm", space)
    request = make_accepted_request(space, make_product(space), 1)
    box = make_box(space)

    with CaptureQueriesContext(connection) as captured:
        assigned = workflow.assign_box(staff, request, box.code)

    assert_makerspace_locked(captured, request.makerspace_id)
    assert type(assigned) is HardwareRequest
    assert (assigned.pk, assigned.status) == (request.pk, HardwareRequest.Status.ACCEPTED)
    request.refresh_from_db()
    assert request.assigned_box_id == box.pk
    scan = BoxScan.objects.get(request=request, context=BoxScan.Context.ISSUE)
    assert (scan.makerspace_id, scan.box_id, scan.actor_id) == (space.pk, box.pk, staff.pk)
    assert_audit_row("box.assigned", space, request, staff, {"box_id": box.pk})
    assert_audit_row("box.scanned", space, scan, staff, {"box_id": box.pk, "request_id": request.pk})


def test_issue_request_locks_request_makerspace(stored_photo):
    space, staff, _, box, request, evidence = issuable("mf-issue-lock")

    with CaptureQueriesContext(connection) as captured:
        issued = workflow.issue_request(staff, request, evidence.pk)

    assert_makerspace_locked(captured, request.makerspace_id, expected=2)  # real code locks twice; removing the workflow lock leaves 1
    assert type(issued) is HardwareRequest
    assert (issued.pk, issued.status) == (request.pk, HardwareRequest.Status.ISSUED)
    request.refresh_from_db()
    assert (request.status, request.issue_evidence_id) == (HardwareRequest.Status.ISSUED, evidence.pk)
    assert_audit_row("request.issued", space, request, staff, {"box_id": box.pk, "evidence_id": evidence.pk, "rejects": []})
    assert_audit_row("evidence.attached", space, evidence, staff,
                     {"request_id": request.pk, "uploaded_by_id": evidence.uploaded_by_id})


def test_set_return_due_locks_request_makerspace_and_returns_the_updated_request():
    space = make_space("mf-due-lock")
    staff = make_member("mf-due-lock-sm", space)
    request = make_accepted_request(space, make_product(space), 1)
    due = request.created_at + timedelta(days=3)

    with CaptureQueriesContext(connection) as captured:
        updated = workflow.set_return_due(staff, request, due)

    assert_makerspace_locked(captured, request.makerspace_id)
    assert type(updated) is HardwareRequest
    assert (updated.pk, updated.return_due_at) == (request.pk, due)
    request.refresh_from_db()
    assert request.return_due_at == due
    assert_audit_row("request.return_due_updated", space, request, staff, {
        "old_due_at": None, "return_due_at": due.isoformat(),
    })


def test_set_return_due_unchanged_returns_request_and_preserves_reminder():
    space = make_space("mf-due-unchanged")
    staff = make_member("mf-due-unchanged-sm", space)
    request = make_accepted_request(space, make_product(space), 1)
    reminder = timezone.now()
    due = reminder + timedelta(days=1)
    request.return_due_at = due
    request.return_reminder_sent_at = reminder
    request.save(update_fields=["return_due_at", "return_reminder_sent_at"])
    audit_count = AuditLog.objects.count()

    unchanged = workflow.set_return_due(staff, request, due)

    assert type(unchanged) is HardwareRequest
    assert (unchanged.pk, unchanged.return_due_at, unchanged.return_reminder_sent_at) == (request.pk, due, reminder)
    request.refresh_from_db()
    assert (request.return_due_at, request.return_reminder_sent_at) == (due, reminder)
    assert AuditLog.objects.count() == audit_count


def test_return_items_locks_request_makerspace_and_stores_empty_checklist(stored_photo):
    space = make_space("mf-return-lock")
    staff = make_member("mf-return-lock-sm", space)
    product = make_product(space)
    request = make_issued_request(space, staff, [(product, 1)])
    item = request.items.get()
    evidence = make_return_evidence(space, staff)

    with CaptureQueriesContext(connection) as captured:
        returned = workflow.return_items(staff, request, **return_payload(request, evidence))

    assert_makerspace_locked(captured, request.makerspace_id, expected=2)  # real code locks twice; removing the workflow lock leaves 1
    assert type(returned) is HardwareRequest
    assert (returned.pk, returned.status) == (request.pk, HardwareRequest.Status.RETURNED)
    event = ReturnEvent.objects.get(request=request)
    assert (event.makerspace_id, event.actor_id, event.evidence_id) == (space.pk, staff.pk, evidence.pk)
    assert event.kit_checklist == []
    scan = BoxScan.objects.get(request=request, context=BoxScan.Context.RETURN)  # fx-a: return scan provenance
    assert_audit_row("request.returned", space, request, staff, {
        "box_id": request.assigned_box_id, "evidence_id": evidence.pk, "scan_id": scan.pk, "capture_source": "",
        "return_event_id": event.pk,
        "items": [{"item_id": item.pk, "product_id": product.pk, "returned": 1, "damaged": 0, "missing": 0}],
        "stock": [{"product_id": product.pk,
                   "before": {"total_quantity": 10, "available_quantity": 9, "reserved_quantity": 0,
                              "issued_quantity": 1, "damaged_quantity": 0, "lost_quantity": 0, "needs_fix_quantity": 0},
                   "after": {"total_quantity": 10, "available_quantity": 10, "reserved_quantity": 0,
                             "issued_quantity": 0, "damaged_quantity": 0, "lost_quantity": 0, "needs_fix_quantity": 0}}],
    })


def test_return_items_flips_the_specific_serialized_asset_and_links_the_event(stored_photo):
    space, staff, product, request, issue_evidence = setup_individual_issue("mf-asset-return")
    asset = make_asset(space, product)
    qr = make_asset_qr(space, asset)
    issued = workflow.issue_request(staff, request, issue_evidence.pk, asset_qr_payloads=[qr.payload])
    evidence = make_return_evidence(space, staff)
    item = issued.items.get()
    payload = return_payload(issued, evidence)
    payload["resolutions"][0]["assets"] = [{"asset_id": asset.pk, "outcome": "returned"}]

    returned = workflow.return_items(staff, issued, **payload)

    assert type(returned) is HardwareRequest
    assert (returned.pk, returned.status) == (request.pk, HardwareRequest.Status.RETURNED)
    event = ReturnEvent.objects.get(request=request)
    link = item.asset_links.get(asset=asset)
    assert (link.outcome, link.return_event_id) == (HardwareRequestItemAsset.Outcome.RETURNED, event.pk)
    asset.refresh_from_db()
    assert asset.status == InventoryAsset.Status.AVAILABLE


def test_return_event_preserves_the_completed_kit_checklist(stored_photo):
    data = kit_setup("mf-kit-return")
    issue_kit(data)

    returned = return_kit(data, [{"key": PRODUCT_KEY, "present": 12}])

    assert type(returned) is HardwareRequest
    assert (returned.pk, returned.status) == (data.request.pk, HardwareRequest.Status.RETURNED)
    event = ReturnEvent.objects.get(request=data.request)
    assert event.kit_checklist == [{
        "key": PRODUCT_KEY, "label": "Driver bits", "owner_label": data.product.name,
        "per_unit": 12, "quantity": 12, "present": 12, "baseline": 12, "issue_present": 12,
    }]
    assert_audit_row("kit.return_recorded", data.space, data.request, data.actor, {})

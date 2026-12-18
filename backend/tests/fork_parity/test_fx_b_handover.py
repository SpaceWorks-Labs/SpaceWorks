"""Reviewed handover correctness, including exact API refusals."""

import pytest
from django.urls import path
from drf_spectacular.generators import SchemaGenerator

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.boxes.models import QrCode
from apps.hardware_requests.handover_views import IssueRequestView
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
from apps.inventory.models import InventoryAsset, TrackingMode
from tests.handout_roles import make_handout_member
from tests.test_admin_direct_loans import make_asset_qr
from tests.test_box_checkout_integrity import eligible_member
from tests.test_issue import (
    assign_box_url, assign_scanned_box, authenticated_client, issue_url,
    make_accepted_request, make_box, make_issue_evidence, make_member, make_product, make_space,
)
from tests.test_request_workflow import accept_url

pytestmark = pytest.mark.django_db


@pytest.fixture
def desk():
    space = make_space("fork-handover")
    return space, make_member("fork-staff", space), eligible_member(space)


def accepted(desk, *, quantity=3, tracking_mode=TrackingMode.QUANTITY):
    space, actor, borrower = desk
    product = make_product(space, total_quantity=quantity, available_quantity=quantity, tracking_mode=tracking_mode)
    request = make_accepted_request(space, product, quantity, borrower)
    box = make_box(space)
    assign_scanned_box(request, box, actor)
    return product, request, box


def issue(desk, request, **payload):
    space, actor, _borrower = desk
    evidence = make_issue_evidence(space, actor)
    return authenticated_client(actor).post(
        issue_url(request), {"evidence_id": evidence.pk, **payload}, format="json",
    )


def assert_reply(response, status, code=None):
    assert (response.status_code, response.data.get("code")) == (status, code), response.data


def assert_unissued(request, product, reserved=3):
    request.refresh_from_db()
    product.refresh_from_db()
    assert (request.status, request.issue_evidence_id) == (HardwareRequest.Status.ACCEPTED, None)
    assert (product.reserved_quantity, product.issued_quantity) == (reserved, 0)


def test_cannot_issue_after_rejecting_every_unit(desk):
    product, request, _box = accepted(desk)
    item = request.items.get()
    assert_reply(issue(desk, request, rejects=[{"item_id": item.pk, "broken": 3}]), 400, "nothing_to_issue")
    assert_unissued(request, product)
    assert not AuditLog.objects.filter(action="request.item_rejected_at_handover").exists()


@pytest.mark.parametrize("handover_role", [False, True])
def test_short_issue_releases_sound_units_and_keeps_approval(desk, handover_role):
    if handover_role:
        desk = (desk[0], make_handout_member("fork-counter", desk[0]), desk[2])
    product, request, box = accepted(desk)
    item = request.items.get()
    result = issue(desk, request, expected_box_id=box.pk, issue_quantities={str(item.pk): 2},
                   short_reason="  Only two needed  ")
    assert_reply(result, 200)
    item.refresh_from_db()
    product.refresh_from_db()
    assert (item.accepted_quantity, item.issued_quantity) == (3, 2)
    assert (product.available_quantity, product.reserved_quantity, product.issued_quantity) == (1, 0, 2)
    assert AuditLog.objects.get(action="request.issued_short", target_id=str(request.pk)).meta == {
        "short_reason": "Only two needed",
        "items": [{"item_id": item.pk, "product_id": product.pk, "accepted": 3, "issued": 2,
                   "broken": 0, "released": 1}],
    }
    assert AuditLog.objects.get(action="request.issued", target_id=str(request.pk)).meta["rejects"] == []


@pytest.mark.parametrize(("quantity", "reason", "code"), [
    (4, "Trial", "invalid_issue_quantity"),
    (-1, "Trial", "invalid_issue_quantity"),
    (2, " ", "short_reason_required"),
    (0, "Trial", "nothing_to_issue"),
])
def test_invalid_short_issue_preserves_reservation(desk, quantity, reason, code):
    product, request, _box = accepted(desk)
    assert_reply(issue(desk, request, issue_quantities={str(request.items.get().pk): quantity},
                       short_reason=reason), 400, code)
    assert_unissued(request, product)


def test_zero_on_one_line_releases_it_and_omitted_line_issues_in_full(desk):
    product, request, _box = accepted(desk)
    second = make_product(desk[0], "Spare", total_quantity=1, available_quantity=0, reserved_quantity=1)
    other_item = HardwareRequestItem.objects.create(request=request, product=second, requested_quantity=1, accepted_quantity=1)
    item = request.items.get(product=product)
    assert_reply(issue(desk, request, issue_quantities={str(item.pk): 0}, short_reason="Spare only"), 200)
    item.refresh_from_db()
    other_item.refresh_from_db()
    product.refresh_from_db()
    assert (item.issued_quantity, other_item.issued_quantity, product.reserved_quantity, product.available_quantity) == (0, 1, 0, 3)


def test_duplicate_counted_reject_is_refused(desk):
    product, request, _box = accepted(desk)
    reject = {"item_id": request.items.get().pk, "broken": 1}
    assert_reply(issue(desk, request, rejects=[reject, reject]), 400, "validation_error")
    assert_unissued(request, product)


@pytest.mark.parametrize(("disposition", "status", "bucket"), [
    ("needs_fix", InventoryAsset.Status.MAINTENANCE, "needs_fix_quantity"),
    ("damaged", InventoryAsset.Status.DAMAGED, "damaged_quantity"),
])
def test_reject_one_tracked_unit_by_qr(desk, disposition, status, bucket):
    product, request, _box = accepted(desk, quantity=2, tracking_mode=TrackingMode.INDIVIDUAL)
    good, broken = [InventoryAsset.objects.create(makerspace=desk[0], product=product, asset_tag=tag)
                    for tag in ("working", "broken")]
    good_qr, broken_qr = [make_asset_qr(desk[0], asset) for asset in (good, broken)]
    assert_reply(issue(desk, request, asset_qr_payloads=[good_qr.payload],
                       rejects=[{"asset_qr_payload": broken_qr.payload, "disposition": disposition}]), 200)
    for row in (good, broken, product, request):
        row.refresh_from_db()
    assert (request.status, good.status, broken.status) == (HardwareRequest.Status.ISSUED, InventoryAsset.Status.ISSUED, status)
    assert (product.reserved_quantity, product.issued_quantity, getattr(product, bucket)) == (0, 1, 1)
    assert list(request.items.get().asset_links.values_list("asset_id", flat=True)) == [good.pk]
    assert AuditLog.objects.get(action="request.item_rejected_at_handover").meta == {
        "item_id": request.items.get().pk, "asset_id": broken.pk, "qr_id": broken_qr.pk,
        "quantity": 1, "disposition": disposition,
    }


@pytest.mark.parametrize(("scenario", "status", "code"), [
    ("outside_request", 400, "validation_error"),
    ("overlap", 409, "invalid_transition"),
    ("short_needs_exact_scans", 400, "validation_error"),
])
def test_tracked_rejects_and_short_issue_require_matching_distinct_scans(desk, scenario, status, code):
    product, request, _box = accepted(desk, quantity=2, tracking_mode=TrackingMode.INDIVIDUAL)
    spare = make_product(desk[0], "Other item", tracking_mode=TrackingMode.INDIVIDUAL)
    assets = [InventoryAsset.objects.create(makerspace=desk[0], product=owner, asset_tag=tag)
              for owner, tag in ((product, "first"), (product, "second"), (spare, "other"))]
    first, second, other = [make_asset_qr(desk[0], asset).payload for asset in assets]
    if scenario == "outside_request":
        payload = {"asset_qr_payloads": [first], "rejects": [{"asset_qr_payload": other}]}
    elif scenario == "overlap":
        payload = {"asset_qr_payloads": [first], "rejects": [{"asset_qr_payload": first}]}
    else:
        payload = {"asset_qr_payloads": [first, second], "issue_quantities": {str(request.items.get().pk): 1},
                   "short_reason": "One unit needed"}
    assert_reply(issue(desk, request, **payload), status, code)
    assert_unissued(request, product, reserved=2)
    assert not InventoryAsset.objects.exclude(status=InventoryAsset.Status.AVAILABLE).exists()


@pytest.mark.parametrize(("disposition", "total", "needs_fix"), [("needs_fix", 3, 1), ("remove", 2, 0)])
def test_audits_each_counted_reject(desk, disposition, total, needs_fix):
    product, request, _box = accepted(desk)
    item = request.items.get()
    assert_reply(issue(desk, request, rejects=[{"item_id": item.pk, "broken": 1, "disposition": disposition}]), 200)
    product.refresh_from_db()
    assert (product.total_quantity, product.needs_fix_quantity) == (total, needs_fix)
    meta = {"item_id": item.pk, "quantity": 1, "disposition": disposition}
    assert list(AuditLog.objects.filter(action="request.item_rejected_at_handover").values_list("meta", flat=True)) == [meta]
    assert AuditLog.objects.get(action="request.issued").meta["rejects"] == [meta]


@pytest.mark.parametrize("stage", ["accept", "issue"])
def test_reviewed_loan_rechecks_requester_standing(desk, stage):
    product, request, _box = accepted(desk)
    if stage == "accept":
        HardwareRequest.objects.filter(pk=request.pk).update(status=HardwareRequest.Status.PENDING_APPROVAL)
        type(product).objects.filter(pk=product.pk).update(reserved_quantity=0, available_quantity=3)
    User.objects.filter(pk=request.requester_id).update(access_status=User.AccessStatus.RESTRICTED)
    result = (authenticated_client(desk[1]).post(accept_url(request), {}, format="json")
              if stage == "accept" else issue(desk, request))
    assert_reply(result, 403, "requester_blocked")
    if stage == "issue":
        assert_unissued(request, product)
    else:
        request.refresh_from_db()
        product.refresh_from_db()
        assert (request.status, product.reserved_quantity) == (HardwareRequest.Status.PENDING_APPROVAL, 0)
        User.objects.filter(pk=request.requester_id).update(access_status=User.AccessStatus.ACTIVE)
        assert_reply(authenticated_client(desk[1]).post(accept_url(request), {}, format="json"), 200)


@pytest.mark.parametrize("change", ["inactive", "expected_id", "revoked"])
def test_issue_rechecks_assigned_box(desk, change):
    product, request, box = accepted(desk)
    expected = box.pk
    if change == "inactive":
        type(box).objects.filter(pk=box.pk).update(is_active=False)
    elif change == "revoked":
        QrCode.objects.create(makerspace=desk[0], target_type=QrCode.TargetType.BOX,
                              target_id=box.pk, payload=box.code, status=QrCode.Status.REVOKED)
    else:
        replacement = make_box(desk[0], "Other box")
        assert_reply(authenticated_client(desk[1]).post(
            assign_box_url(request), {"box_code": replacement.code}, format="json",
        ), 200)
    assert_reply(issue(desk, request, expected_box_id=expected), 409, "box_unavailable")
    assert_unissued(request, product)


def test_assign_conflict_names_holder_allows_rescan_and_releases_on_cancel(desk):
    product, holder, box = accepted(desk)
    space, actor, borrower = desk
    other = make_accepted_request(space, make_product(space, "Other tool"), 1, borrower)
    client = authenticated_client(actor)
    payload = {"box_code": box.code}
    response = client.post(assign_box_url(other), payload, format="json")
    assert_reply(response, 409, "box_unavailable")
    assert f"#{holder.pk}" in response.data["detail"]
    assert_reply(client.post(assign_box_url(holder), payload, format="json"), 200)
    assert_reply(client.post(f"/api/v1/admin/makerspace/{space.pk}/requests/{holder.pk}/cancel",
                             {}, format="json"), 200)
    assert_reply(client.post(assign_box_url(other), payload, format="json"), 200)


@pytest.mark.parametrize("tracking", [TrackingMode.QUANTITY, TrackingMode.INDIVIDUAL])
def test_cancel_reconciliation_error_names_item_counts_and_next_action(desk, tracking):
    product, request, _box = accepted(desk, tracking_mode=tracking)
    if tracking == TrackingMode.QUANTITY:
        type(product).objects.filter(pk=product.pk).update(reserved_quantity=1, available_quantity=2)
    space, actor, _borrower = desk
    response = authenticated_client(actor).post(
        f"/api/v1/admin/makerspace/{space.pk}/requests/{request.pk}/cancel", {}, format="json",
    )
    assert_reply(response, 409, "insufficient_stock")
    assert product.name in response.data["detail"]
    assert "3" in response.data["detail"]
    assert ("1" if tracking == TrackingMode.QUANTITY else "0") in response.data["detail"]
    assert "Reconcile" in response.data["detail"] and "then cancel again" in response.data["detail"]
    assert_unissued(request, product, reserved=1 if tracking == TrackingMode.QUANTITY else 3)


def test_archived_line_must_be_declined_before_accepting(desk):
    space, actor, borrower = desk
    product = make_product(space)
    archived = make_product(space, "Archived")
    request = HardwareRequest.objects.create(makerspace=space, requester=borrower, requester_username=borrower.username)
    live_line = HardwareRequestItem.objects.create(request=request, product=product, requested_quantity=1)
    HardwareRequestItem.objects.create(request=request, product=archived, requested_quantity=1)
    type(archived).objects.filter(pk=archived.pk).update(is_archived=True)
    client = authenticated_client(actor)
    assert_reply(client.post(accept_url(request), {}, format="json"), 400, "product_archived")
    request.refresh_from_db()
    product.refresh_from_db()
    assert (request.status, product.reserved_quantity) == (HardwareRequest.Status.PENDING_APPROVAL, 0)
    response = client.post(accept_url(request), {"accepted_quantities": [{"item_id": live_line.pk, "quantity": 1}]}, format="json")
    assert_reply(response, 200)


def test_generated_issue_schema_exposes_short_issue_and_typed_refusals():
    schema = SchemaGenerator(patterns=[
        path("api/v1/admin/requests/<int:pk>/issue", IssueRequestView.as_view(), name="request-issue"),
    ]).get_schema(public=True)
    operation = next(iter(schema["paths"].values()))["post"]
    assert {"400", "403", "409"} <= operation["responses"].keys()
    ref = operation["requestBody"]["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[1]
    properties = schema["components"]["schemas"][ref]["properties"]
    assert {"issue_quantities", "short_reason", "expected_box_id", "rejects"} <= properties.keys()
    assert properties["issue_quantities"]["additionalProperties"]["type"] == "integer"

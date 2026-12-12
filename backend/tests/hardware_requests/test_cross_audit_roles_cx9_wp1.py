"""CX9 WP1: independent fixed-role expectations for real desk HTTP operations."""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.services_device_tokens import issue_device_token_pair
from apps.audit.models import AuditLog
from apps.evidence.models import EvidencePhoto
from apps.hardware_requests.models import PublicToolLoan
from tests.accounts.account_factories import device_grant
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import send, snapshot
from tests.return_helpers import make_accepted_request, make_issued_request, return_payload

pytestmark = [pytest.mark.django_db, pytest.mark.area_lending,
              pytest.mark.area_guest_handover, pytest.mark.area_evidence_uploads]
ROLES = ["space_manager", "inventory_manager", "machine_manager", "event_manager", "booking_manager",
         "handover", "technician", "shop_manager", "fundraising", "member"]
HANDOVER_ROLES = {"space_manager", "inventory_manager", "handover"}
# The notification seam writes one durable intent per staff audience (notification_loan_lifecycle.notify):
# the two managers see three, the handover-only role two. Pinned exactly, observed 2026-11-19.
INTENTS = {"space_manager": ["notification.intent_created"] * 3, "inventory_manager": ["notification.intent_created"] * 3,
           "handover": ["notification.intent_created"] * 2}


def role_client(actor, space, native, member=False):
    if native and member:
        client = APIClient()
        grant = device_grant(actor)  # Member tokens must never acquire staff authority.
        access, _, _ = issue_device_token_pair(actor, grant)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}", HTTP_X_MAKERSPACE_ID=str(space.pk))
        return client
    return client_for(actor, space, native)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("slug", ROLES)
@pytest.mark.parametrize("operation", ["assign", "return", "direct", "upload"])
def test_ten_roles_get_exact_desk_results_and_refusals_write_nothing(native, slug, operation, monkeypatch):
    space, _, borrower, product, issue, returned = handout_world(native, monkeypatch)
    actor = staff_account(space, "wp1-role-actor", slug)
    client = role_client(actor, space, native, slug == "member")
    if operation == "assign":
        row = make_accepted_request(space, product, 1)
        from tests.return_helpers import make_box
        box = make_box(space)
        url, body = reverse("hardware_requests:request-assign-box", args=[row.pk]), {"box_code": box.code}
        actions, status = ["box.assigned", "box.scanned"], 200
    elif operation == "return":
        row = make_issued_request(space, borrower, [(product, 2)])
        url, body = reverse("hardware_requests:guest-admin-request-return", args=[row.pk]), return_payload(row, returned)
        actions, status = ["request.returned", "evidence.attached", "box.scanned", *INTENTS.get(slug, [])], 200
    elif operation == "direct":
        url = reverse("hardware_requests:direct-loans", args=[space.pk])
        body = {"borrower_id": borrower.pk, "evidence_id": issue.pk, "remark": "Checked at desk",
                "items": [{"product_id": product.pk, "quantity": 2}]}
        actions, status = ["evidence.attached", "admin_direct.checked_out", "loan.lifecycle_confirmed", *INTENTS.get(slug, [])], 201
    else:
        monkeypatch.setattr("apps.evidence.services_upload.presigned_upload",
            lambda key, content_type, **bounds: {"url": "https://storage.invalid/staging", "fields": {"key": f"staging/{key}"}})
        url = f"/api/v1/admin/makerspaces/{space.pk}/uploads/evidence-url"
        body = {"evidence_type": "issue", "content_type": "image/png", "size": 77}
        actions, status = ["evidence.upload_url_issued"], 201
    before, baseline = snapshot(), AuditLog.objects.count()
    if slug not in HANDOVER_ROLES:
        with no_domain_writes():
            response = send(client, "POST", url, body)
        # Decision 593 conceals the request on the browser assign and return routes from members.
        concealed = not native and slug == "member" and operation in {"assign", "return"}
        assert response_pair(response) == ((404, "not_found") if concealed else (403, "permission_denied"))
        assert snapshot() == before
        return
    response = send(client, "POST", url, body)
    assert response_pair(response) == (status, None)
    got = list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[baseline:])
    assert got == actions, got
    product.refresh_from_db()
    if operation == "assign":
        row.refresh_from_db()
        assert row.assigned_box_id == box.pk
    elif operation == "return":
        row.refresh_from_db()
        assert (row.status, product.available_quantity, product.issued_quantity) == ("returned", 10, 0)
    elif operation == "direct":
        loan = PublicToolLoan.objects.get(pk=response.data["id"])
        assert (loan.requester_id, loan.request.issue_evidence_id) == (borrower.pk, issue.pk)
        assert (product.available_quantity, product.issued_quantity) == (8, 2)
    else:
        photo = EvidencePhoto.objects.get(pk=response.data["evidence_id"])
        assert (photo.uploaded_by_id, photo.consumption_state, photo.size_bytes) == (actor.pk, "unconsumed", 77)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("entry", ["reviewed", "direct"])
@pytest.mark.parametrize("mode", ["zero", "master_off", "domain_off", "paid_unclaimed"])
def test_real_issue_entrypoints_charge_zero_or_exact_rental_without_online_rail(
        native, entry, mode, monkeypatch, django_capture_on_commit_callbacks):
    from decimal import Decimal
    from apps.hardware_requests import workflow
    from apps.payments.models import Payment
    from tests.payments.pricing.helpers import rate
    space, client, actor, product, issue, _ = handout_world(native, monkeypatch)
    space.enabled_modules = [key for key in space.enabled_modules if key != "payments"]
    space.enabled_features = sorted(set(space.enabled_features) | {"charges.enabled", "charges.loans", "charges.pricing"})
    if mode != "zero":
        rate(space, "loans", rental_per_loan="3.00")
    if mode == "master_off":
        space.enabled_features.remove("charges.enabled")
    elif mode == "domain_off":
        space.enabled_features.remove("charges.loans")
    space.save(update_fields=["enabled_modules", "enabled_features"])
    if entry == "reviewed":
        from apps.hardware_requests.models import HardwareRequest
        from tests.return_helpers import make_box
        row = make_accepted_request(space, product, 2)
        from tests.accounts.account_factories import make_membership
        # The helper creates a new non-member. Decision 223 requires a live
        # guest pass for that person; this matrix exercises member rental fees.
        make_membership(row.requester, space)
        HardwareRequest.objects.filter(pk=row.pk).update(status="pending_approval")
        row = workflow.accept_request(actor, row)
        workflow.assign_box(actor, row, make_box(space).code)
        url, body = reverse("hardware_requests:request-issue", args=[row.pk]), {"evidence_id": issue.pk}
    else:
        url = reverse("hardware_requests:direct-loans", args=[space.pk])
        body = {"borrower_id": actor.pk, "evidence_id": issue.pk, "items": [{"product_id": product.pk, "quantity": 2}]}
    with django_capture_on_commit_callbacks(execute=True):
        response = send(client, "POST", url, body)
    assert response_pair(response) == (200 if entry == "reviewed" else 201, None)
    product.refresh_from_db()
    assert (product.available_quantity, product.reserved_quantity, product.issued_quantity) == (8, 0, 2)
    charges = Payment.objects.filter(makerspace=space)
    if mode == "paid_unclaimed":
        charge = charges.get()
        assert (charge.subject_type, charge.amount, charge.currency, charge.provider, charge.status) == (
            "loan_rental", Decimal("6.00"), "usd", "unclaimed", "pending")
    else:
        assert charges.count() == 0


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("roles,allowed", [(("handover",), False), (("handover", "event_manager"), False),
                                         (("handover", "inventory_manager"), True)])
@pytest.mark.parametrize("verb", ["accept", "reject"])
def test_handover_combination_adds_inventory_review_authority_only(native, roles, allowed, verb, monkeypatch):
    from apps.hardware_requests.models import HardwareRequest
    space, _, borrower, product, _, _ = handout_world(native, monkeypatch)
    actor = staff_account(space, "wp1-combined", *roles)
    client = client_for(actor, space, native)
    row = make_accepted_request(space, product, 1)
    HardwareRequest.objects.filter(pk=row.pk).update(status="pending_approval")
    before, baseline = snapshot(), AuditLog.objects.count()
    response = send(client, "POST", reverse(f"hardware_requests:request-{verb}", args=[row.pk]), {"reason": "Unavailable"})
    if allowed:
        assert response_pair(response) == (200, None)
        row.refresh_from_db()
        assert row.status == ("accepted" if verb == "accept" else "rejected")
        got = list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[baseline:])
        assert got == [f"request.{row.status}", *INTENTS["space_manager"]], got
    else:
        assert response_pair(response) == (403, "permission_denied")
        assert snapshot() == before

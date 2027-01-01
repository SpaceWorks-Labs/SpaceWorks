from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.hardware_requests import services_return_reminders as reminders
from apps.hardware_requests.models import HardwareRequest, ReturnEvent
from tests.return_helpers import (
    authenticated_client, make_accepted_request, make_issue_evidence, make_issued_request,
    make_member, make_product, make_return_evidence, make_space, make_user, return_url,
)
from tests.test_admin_direct_loans import direct_payload, direct_url, eligible_member
from tests.test_return_reminders import make_request as overdue_request


pytestmark = pytest.mark.django_db


@pytest.fixture
def stored_evidence(monkeypatch):
    monkeypatch.setattr("apps.evidence.storage.delete_object", lambda _key: True)


def check(response, status, code=None):
    assert response.status_code == status, response.data
    assert response.data.get("code") == code, response.data


def entry(space, subject, action):
    return AuditLog.objects.get(makerspace=space, target_id=str(subject.pk), action=action)


def test_unroutable_reminder_leaves_room_for_untried_requests(monkeypatch):
    now = timezone.now()
    space = make_space("fx-i-reminder")
    product = make_product(space)
    earlier = overdue_request(
        space, product, status=HardwareRequest.Status.ISSUED,
        contact_email="earlier@example.com", due_at=now - timedelta(days=2),
    )
    later = overdue_request(
        space, product, status=HardwareRequest.Status.ISSUED,
        contact_email="later@example.com", due_at=now - timedelta(days=1),
    )
    attempted = []

    def notify(request, **_more):
        attempted.append(request.pk)
        return request.pk == later.pk or attempted.count(earlier.pk) == 2

    monkeypatch.setattr(reminders.notifications, "notify_return_due", notify)
    assert reminders.run_return_reminders(now=now, limit=1) == {"sent": 0, "skipped": 1}
    assert reminders.run_return_reminders(now=now + timedelta(minutes=1), limit=1) == {"sent": 1, "skipped": 0}
    assert attempted == [earlier.pk, later.pk]
    earlier.refresh_from_db()
    later.refresh_from_db()
    assert earlier.return_reminder_sent_at is None
    assert later.return_reminder_sent_at == now + timedelta(minutes=1)
    assert earlier.return_reminder_retry_at == now + timedelta(hours=24)
    report = entry(space, earlier, "request.return_reminder_attempted")
    assert report.meta == {
        "queued": False, "return_due_at": earlier.return_due_at.isoformat(),
        "retry_at": earlier.return_reminder_retry_at.isoformat(),
    }
    assert reminders.run_return_reminders(now=earlier.return_reminder_retry_at, limit=1) == {"sent": 1, "skipped": 0}
    assert attempted == [earlier.pk, later.pk, earlier.pk]


def test_each_reviewed_return_has_its_own_event_and_stock_movement(stored_evidence):
    space = make_space("fx-i-return")
    actor = make_member("fx-i-return-manager", space)
    product = make_product(space)
    request = make_issued_request(space, actor, [(product, 2)])
    item = request.items.get()
    client = authenticated_client(actor)

    for issued, action in [(2, "request.partially_returned"), (1, "request.returned")]:
        evidence = make_return_evidence(space, actor)
        check(client.post(return_url(request), {
            "evidence_id": evidence.pk, "box_code": request.assigned_box.code,
            "remark": "One counted unit returned", "resolutions": [{"item_id": item.pk, "returned": 1}],
        }, format="json"), 200)
        audit = entry(space, request, action)
        assert audit.meta["return_event_id"] == ReturnEvent.objects.get(evidence=evidence).pk
        assert audit.meta["items"] == [{
            "item_id": item.pk, "product_id": product.pk, "returned": 1, "damaged": 0, "missing": 0,
        }]
        stock, = audit.meta["stock"]
        assert stock["product_id"] == product.pk
        assert (stock["before"]["issued_quantity"], stock["after"]["issued_quantity"]) == (issued, issued - 1)
        assert (stock["before"]["available_quantity"], stock["after"]["available_quantity"]) == (10 - issued, 11 - issued)


def test_accept_audits_the_reserved_line_and_stock():
    space = make_space("fx-i-accept")
    actor = make_member("fx-i-accept-manager", space)
    borrower = make_user("fx-i-accept-borrower")
    product = make_product(space)
    request = HardwareRequest.objects.create(makerspace=space, requester=borrower, requester_username=borrower.username)
    item = request.items.create(product=product, requested_quantity=3)
    check(authenticated_client(actor).post(
        reverse("hardware_requests:request-accept", args=[request.pk]),
        {"accepted_quantities": [{"item_id": item.pk, "quantity": 2}]}, format="json",
    ), 200)
    audit = entry(space, request, "request.accepted")
    assert audit.meta["items"] == [{"item_id": item.pk, "product_id": product.pk, "accepted": 2}]
    stock, = audit.meta["stock"]
    assert (stock["before"]["reserved_quantity"], stock["after"]["reserved_quantity"]) == (0, 2)
    assert (stock["before"]["available_quantity"], stock["after"]["available_quantity"]) == (10, 8)


def test_cancel_audits_the_released_line_and_stock():
    space = make_space("fx-i-cancel")
    actor = make_member("fx-i-cancel-manager", space)
    product = make_product(space, available_quantity=8, reserved_quantity=2)
    request = make_accepted_request(space, product, 2)
    item = request.items.get()
    check(authenticated_client(actor).post(
        reverse("hardware_requests:staff-request-cancel", args=[space.pk, request.pk]),
        {"reason": "No longer needed"}, format="json",
    ), 200)
    audit = entry(space, request, "request.cancelled")
    assert audit.meta["released_units"] == 2
    assert audit.meta["items"] == [{"item_id": item.pk, "product_id": product.pk, "released": 2}]
    stock, = audit.meta["stock"]
    assert (stock["before"]["reserved_quantity"], stock["after"]["reserved_quantity"]) == (2, 0)
    assert (stock["before"]["available_quantity"], stock["after"]["available_quantity"]) == (8, 10)


def test_direct_issue_audits_the_issued_line_and_stock(stored_evidence):
    space = make_space("fx-i-direct")
    actor = make_member("fx-i-direct-manager", space)
    borrower = eligible_member(space)
    product = make_product(space)
    response = authenticated_client(actor).post(direct_url(space), direct_payload(
        makerspace=space, borrower=borrower,
        evidence_id=make_issue_evidence(space, actor).pk,
        items=[{"product_id": product.pk, "quantity": 1}],
    ), format="json")
    check(response, 201)
    audit = entry(space, product, "admin_direct.checked_out")
    assert audit.meta["loan_id"] == response.data["id"]
    assert audit.meta["quantity"] == 1
    request = HardwareRequest.objects.get(pk=audit.meta["request_id"])
    assert audit.meta["item_id"] == request.items.get().pk
    stock = audit.meta["stock"]
    assert (stock["before"]["issued_quantity"], stock["after"]["issued_quantity"]) == (0, 1)
    assert (stock["before"]["available_quantity"], stock["after"]["available_quantity"]) == (10, 9)

"""DEEP-UX-1: the staff request queues narrow by status, item, overdue/due window and request date.

Filters only narrow inside a queue's own scope: a status from another queue is refused, never widened into.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
from tests.test_request_workflow import authenticated_client, make_hardware_request, make_member, make_product, make_space

pytestmark = pytest.mark.django_db
S = HardwareRequest.Status


def url(space, queue, query=""):
    return f"/api/v1/admin/makerspace/{space.id}/{queue}{'?' + query if query else ''}"


def ids(response):
    assert response.status_code == 200, response.data
    return {row["id"] for row in response.data["results"]}


def loan(space, product, due_in_hours, status=S.ISSUED):
    row = make_hardware_request(space, product, status=status)
    row.return_due_at = timezone.now() + timedelta(hours=due_in_hours)
    row.issued_at = timezone.now() - timedelta(days=1)
    row.save(update_fields=["return_due_at", "issued_at"])
    return row


def test_active_loans_overdue_and_status_filters():
    space = make_space("dux1-active")
    client = authenticated_client(make_member("dux1-active-sm", space))
    product = make_product(space)
    late = loan(space, product, -48)
    partial_late = loan(space, product, -2, status=S.PARTIALLY_RETURNED)
    later = loan(space, product, 24 * 10)

    assert ids(client.get(url(space, "active-loans"))) == {late.id, partial_late.id, later.id}
    assert ids(client.get(url(space, "active-loans", "overdue=true"))) == {late.id, partial_late.id}
    assert ids(client.get(url(space, "active-loans", "overdue=true&status=partially_returned"))) == {partial_late.id}
    assert ids(client.get(url(space, "active-loans", "overdue=false"))) == {late.id, partial_late.id, later.id}


def test_active_loans_due_window_matches_ledger_windows():
    space = make_space("dux1-due")
    client = authenticated_client(make_member("dux1-due-sm", space))
    product = make_product(space)
    loan(space, product, -5)
    far = loan(space, product, 24 * 30)

    assert far.id not in ids(client.get(url(space, "active-loans", "due=soon")))
    assert client.get(url(space, "active-loans", "due=yesterday")).status_code == 400


def test_history_status_filter_stays_inside_terminal_statuses():
    space = make_space("dux1-history")
    client = authenticated_client(make_member("dux1-history-sm", space))
    product = make_product(space)
    returned = make_hardware_request(space, product, status=S.RETURNED)
    closed = make_hardware_request(space, product, status=S.CLOSED_WITH_ISSUE)
    make_hardware_request(space, product, status=S.ISSUED)

    assert ids(client.get(url(space, "request-history", "status=closed_with_issue"))) == {closed.id}
    assert ids(client.get(url(space, "request-history", "status=returned"))) == {returned.id}
    # A status from another queue never widens history into active loans.
    assert client.get(url(space, "request-history", "status=issued")).status_code == 400
    # History rows have no live deadline, so the due filters are refused there.
    assert client.get(url(space, "request-history", "overdue=true")).status_code == 400
    assert client.get(url(space, "request-history", "ordering=-updated_at")).status_code == 200


def test_product_filter_and_request_date_range():
    space = make_space("dux1-product")
    client = authenticated_client(make_member("dux1-product-sm", space))
    drill, saw = make_product(space, name="Drill"), make_product(space, name="Saw")
    with_drill = make_hardware_request(space, drill)
    with_saw = make_hardware_request(space, saw)
    HardwareRequestItem.objects.create(request=with_saw, product=drill, requested_quantity=1)
    only_saw = make_hardware_request(space, saw)
    HardwareRequest.objects.filter(pk=only_saw.pk).update(created_at=timezone.now() - timedelta(days=40))

    assert ids(client.get(url(space, "pending-requests", f"product={drill.id}"))) == {with_drill.id, with_saw.id}
    recent = (timezone.now() - timedelta(days=7)).date().isoformat()
    assert only_saw.id not in ids(client.get(url(space, "pending-requests", f"created_after={recent}")))
    old = (timezone.now() - timedelta(days=30)).date().isoformat()
    assert ids(client.get(url(space, "pending-requests", f"created_before={old}"))) == {only_saw.id}
    assert client.get(url(space, "pending-requests", "product=abc")).status_code == 400
    assert client.get(url(space, "pending-requests", "created_after=2026-13-01")).status_code == 400
    assert client.get(url(space, "pending-requests", "created_after=2026-02-01&created_before=2026-01-01")).status_code == 400


def test_product_filter_never_reaches_another_tenant():
    own, other = make_space("dux1-own"), make_space("dux1-other")
    client = authenticated_client(make_member("dux1-own-sm", own))
    foreign_product = make_product(other)
    make_hardware_request(other, foreign_product)

    assert ids(client.get(url(own, "pending-requests", f"product={foreign_product.id}"))) == set()

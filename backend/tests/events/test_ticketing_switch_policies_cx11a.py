"""Ticketing policy switches: orders remain valid while their optional effects disappear."""
import re
from decimal import Decimal

import pytest
from django.apps import apps
from django.db import connection
from django.urls import reverse

from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import policy_cycle, restore
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_ev_support import disable
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("events_rail")]
# The offer is recorded with its replay marks; these requests send no key.
NO_KEY = {"idempotency_key_fingerprint": None, "idempotency_payload_fingerprint": None}


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.transfers", "events.orders"])
def test_ticket_transfer_switch_off_refuses_before_dml_and_restores_same_ticket(native, key):
    from tests.events.orders_helpers import settings_for
    from tests.events.ticketing_helpers import account
    from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes
    space, _, _, rows = world(False)
    settings_for(rows["event"], transfers_allowed=True)
    registration = rows["registration"]
    client = member_client(registration.member, native)
    foreign = member_client(account("transfer-outsider"), native)
    kwargs = {"makerspace_id": space.pk, "pk": registration.pk}
    url = reverse("member-ticket-transfer", kwargs=kwargs)
    missing_url = reverse("member-ticket-transfer", kwargs={**kwargs, "pk": 2147483647})
    body = {"email": "recipient@example.test"}
    transfer_model = apps.get_model("events", "EventTicketTransfer")
    logs = apps.get_model("audit", "AuditLog").objects.filter(makerspace=space,
        actor=registration.member, action="event.ticket_transfer_offered", target_id=str(registration.pk))

    def outsiders():
        with no_domain_writes():
            denied = foreign.post(url, body, format="json")
            for probe in (client, foreign):
                missing = probe.post(missing_url, body, format="json")
                assert response_pair(missing) == (404, "not_found")
                assert missing.content == denied.content
        assert response_pair(denied) == (404, "not_found")

    outsiders()
    first = client.post(url, body, format="json")
    assert response_pair(first) == (201, None)
    transfer = transfer_model.objects.get(pk=first.data["id"])
    assert (transfer.registration_id, transfer.from_member_id, transfer.to_email, transfer.status,
        transfer.accepted_by_id, transfer.decided_at) == (
        registration.pk, registration.member_id, body["email"], "pending", None, None)
    assert list(logs.values_list("action", "meta")) == [("event.ticket_transfer_offered",
        {**NO_KEY, "registration_id": registration.pk, "transfer_id": transfer.pk})]
    kept = domain_snapshot()
    retained = transfer_model.objects.filter(pk=transfer.pk).values().get()
    field, original = disable(space, key)
    with no_domain_writes():
        off = client.post(url, body, format="json")
    assert response_pair(off) == (404, "module_disabled" if key == "events" else "feature_disabled")
    outsiders()
    assert transfer_model.objects.filter(pk=transfer.pk).values().get() == retained
    assert domain_snapshot() == kept
    restore(space, field, original)
    outsiders()
    assert domain_snapshot() == kept
    restored = client.post(url, {"email": "second@example.test"}, format="json")
    assert response_pair(restored) == (201, None)
    assert list(transfer_model.objects.filter(registration=registration).order_by("pk").values_list(
        "pk", "from_member_id", "to_email", "status")) == [
        (transfer.pk, registration.member_id, body["email"], "cancelled"),
        (restored.data["id"], registration.member_id, "second@example.test", "pending")]
    assert list(logs.order_by("pk").values_list("meta", flat=True)) == [
        {**NO_KEY, "registration_id": registration.pk, "transfer_id": pk} for pk in (transfer.pk, restored.data["id"])]
    registration.refresh_from_db()
    assert (registration.member_id, registration.status) == (transfer.from_member_id, "registered")


@pytest.mark.parametrize("native", [False, True])
def test_seat_hold_policy_changes_only_the_hold_and_retains_the_order_and_debt(native):
    space, _, _, rows = world(False)
    from tests.events.ticketing_helpers import account
    event = rows["event"]
    event.registration_audience = "accounts"
    event.save(update_fields=["registration_audience"])
    buyer = account("cx11a-hold-buyer")
    client = member_client(buyer, native)
    ticket = apps.get_model("events", "EventTicketType").objects.create(makerspace=space, event=event, name="Retained paid ticket", amount=Decimal("5"))
    hold_model = apps.get_model("events", "EventCheckoutHold")
    url = reverse("member-event-orders", kwargs={"makerspace_id": space.pk, "event_id": event.pk})
    before = domain_snapshot()
    def forbid_hold(execute, sql, params, many, context):
        assert not (re.match(r"\s*(INSERT|UPDATE|DELETE)\b", sql, re.I) and hold_model._meta.db_table in sql), sql
        return execute(sql, params, many, context)
    for enabled in (True, False, True):
        if not enabled:
            field, original = disable(space, "events.seat_holds")
        elif 'original' in locals():
            restore(space, field, original)
        from contextlib import nullcontext
        with rolled_back(), (nullcontext() if enabled else connection.execute_wrapper(forbid_hold)):
            response = client.post(url, {"tickets": [{"ticket_type_id": ticket.pk, "quantity": 1}]}, format="json")
            assert response_pair(response) == (201, None), getattr(response, "data", None)
            order = apps.get_model("events", "EventOrder").objects.get(event=event, buyer=buyer)
            debt = apps.get_model("payments", "Payment").objects.get(subject_type="event_order", subject_id=order.pk)
            assert (order.status, order.total, debt.status, debt.amount, debt.provider) == (
                "pending", Decimal("5"), "pending", Decimal("5"), "unclaimed")
            assert hold_model.objects.filter(order=order, seats=1).exists() is enabled
        assert domain_snapshot() == before


def test_refund_ticket_cancellation_policy_refuses_off_and_restores_same_ledger_subject():
    from apps.payments.exceptions_refunds import RefundNotAllowed
    from apps.payments.refund_ticket_cancel import require_cancel_tickets_allowed
    space, _, _, rows = world(False)
    payment = apps.get_model("payments", "Payment").objects.create(makerspace=space, member=rows["registration"].member,
        subject_type="event_registration", subject_id=rows["registration"].pk, amount=Decimal("5"), currency="usd", provider="unclaimed", created_by=rows["role"].member)
    case = apps.get_model("payments", "RefundCase").objects.create(payment=payment, kind="request", area="events",
        reason_code="member_request", requested_by=rows["registration"].member)
    payment.makerspace = space
    def read():
        try:
            return require_cancel_tickets_allowed(case)
        except RefundNotAllowed as error:
            return error.status_code, error.detail["code"]
    policy_cycle(space, "events.refund_cancels_tickets", read, None, (400, "refund_cancel_tickets_unavailable"))

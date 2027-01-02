"""Switch loss cannot decrypt a freshly fetched transfer or named seat."""
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.encryption.crypto import is_envelope
from apps.encryption.models import MakerspaceEncryptionKey
from apps.events import orders_claims, transfers
from apps.events.models import EventOrder, EventOrderLine, EventOrderSeat, EventTicketTransfer, EventRegistration
from apps.events.orders_attendees import token_digest
from apps.events.submissions import pii
from tests.events.admission_support_r37_cx11a import loss_at
from tests.events.orders_helpers import settings_for
from tests.events.preparation_helpers_r18_cx11a import cold_event_world, block_all_preparation  # noqa: F401
from tests.events.test_preparation_refusals_r16_cx11a import retained
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def addressed(world_tuple, operation):
    space, event, actor, registration, recipient, _, clients = world_tuple
    settings_for(event, transfers_allowed=True)
    token = uuid4().hex
    cold = MakerspaceEncryptionKey.objects.filter(makerspace=space).exists()
    with pii.prepare_documents(event.pk) if cold else override_settings(PII_ENCRYPTION_ENABLED=False):
        if operation == "transfer":
            row = EventTicketTransfer.objects.create(makerspace=space, registration=registration,
                from_member=registration.member, to_email=recipient.email,
                token_digest=token_digest(token), expires_at=event.starts_at)
            field, route = "to_email", "member-ticket-transfer-accept"
        else:
            order = EventOrder.objects.create(makerspace=space, event=event,
                buyer=recipient if operation == "buyer_seat" else registration.member, status="paid", currency="USD")
            line = EventOrderLine.objects.create(order=order, kind="ticket", label="General", quantity=1,
                seats_per_unit=1, unit_amount=0, line_total=0)
            row = EventOrderSeat.objects.create(makerspace=space, event=event, order=order, line=line,
                attendee_email=recipient.email, claim_token_digest=token_digest(token))
            field, route = "attendee_email", "member-ticket-claim"
    raw = type(row).objects.filter(pk=row.pk).values_list(field, flat=True).get()
    assert is_envelope(raw) == cold
    kwargs = {"token": token}
    if operation == "buyer_seat":
        route = "member-order-seat-claim"
        kwargs = {"makerspace_id": space.pk, "order_id": row.order_id, "seat_id": row.pk}
    return SimpleNamespace(space=space, event=event, actor=actor), row, token, clients, reverse(route, kwargs=kwargs)


def raw_seat(row):
    return type(row).objects.filter(pk=row.pk).values().get()


def assert_only_the_reason_was_kept(space, row, before, seat_before):
    """Decision 2265: a refused claim leaves its reason on the paid place, and nothing else.

    The note is its own admitted write after the refusal, so a space without a key gets one then.
    """
    changed = {name: value for name, value in raw_seat(row).items() if value != seat_before[name]}
    assert set(changed) == {"seating_problem", "seating_checked_at"}, set(changed)
    assert changed["seating_problem"] in {"try_again", "not_allowed"}
    domain, keys, audits, receipts = retained(space)
    assert receipts == before[3]
    new = list(AuditLog.objects.order_by("pk").values_list("action", flat=True))[before[2]:]
    allowed = {"events.EventOrderSeat", "audit.AuditLog"}
    if before[1]:
        assert keys == before[1]
    else:
        assert len(keys) == 1
        allowed |= {label for label in domain if label.startswith("encryption.")}
        new = [action for action in new if not action.startswith("encryption.")]
    assert new == ["event.seat_not_filled"]
    assert {label for label in domain if domain[label] != before[0][label]} <= allowed


CASES = [(operation, key) for operation in ("transfer", "seat", "buyer_seat")
         for key in ("events", "events.transfers" if operation == "transfer" else "events.orders",
                     "membership", "member_accounts")]


@pytest.mark.parametrize("operation,key", CASES)
@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("phase", ["entry", "shared"])
def test_recipient_switch_loss_precedes_encrypted_address_broker_preparation_and_writes(
        cold_event_world, monkeypatch, operation, key, native, phase):
    world, row, token, clients, url = addressed(cold_event_world, operation)
    recipient = cold_event_world[4]
    field = "enabled_features" if "." in key else "enabled_modules"
    original = list(getattr(world.space, field))
    command = "transfers._accept" if operation == "transfer" else "orders_claims._claim"
    private_module, private_name = (transfers, "require_recipient") if operation == "transfer" else (orders_claims, "require_claimant")
    def change():
        from apps.core.lock_order import makerspace_write_boundary

        with makerspace_write_boundary((world.space.pk,), role="write", pii_tenants=()):
            setattr(world.space, field, [item for item in original if item != key])
            world.space.save(update_fields=[field])
    def send():
        cache.clear()
        return clients[native].post(url, {}, format="json")
    before, seat_before = retained(world.space), raw_seat(row)
    with loss_at(monkeypatch, world, command, phase, change, projection=[(private_module, private_name)]):
        denied = send()
    expected = (403, "membership_required") if key in {"membership", "member_accounts"} else (
        404, "feature_disabled" if "." in key else "module_disabled")
    assert response_pair(denied) == expected, denied.data
    if operation == "transfer" or key == "events":
        assert retained(world.space) == before
    else:
        assert_only_the_reason_was_kept(world.space, row, before, seat_before)
    setattr(world.space, field, original)
    world.space.save(update_fields=[field])
    restored = send()
    assert response_pair(restored) == (201, None), restored.data
    if operation == "transfer":
        row.refresh_from_db()
        registration = row.registration
        assert (row.status, row.accepted_by_id) == ("accepted", recipient.pk)
        action = "event.ticket_transferred"
    else:
        row.refresh_from_db()
        registration = row.registration
        assert (row.status, row.registration_id) == ("claimed", restored.data["registration_id"])
        # The link is spent by its status; its taker alone may read or repeat it (screens-05-r2 F4).
        with pytest.raises(orders_claims.OrderRefused):
            orders_claims.open_claim(token, world.actor)
        assert orders_claims.open_claim(token, recipient).pk == row.pk
        action = "event.seat_claimed"
    assert (registration.member_id, registration.email, registration.status) == (recipient.pk, recipient.email, "registered")
    assert AuditLog.objects.filter(makerspace=world.space, action=action).count() == 1


@pytest.mark.parametrize("operation", ["transfer", "seat"])
@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("key", ["events", "membership", "member_accounts", "owning_capability"])
def test_invalid_bearer_conceals_switches_without_any_recipient_read(cold_event_world, monkeypatch, operation, native, key):
    world, _, _, clients, _ = addressed(cold_event_world, operation)
    if key == "owning_capability":
        key = "events.transfers" if operation == "transfer" else "events.orders"
    field = "enabled_features" if "." in key else "enabled_modules"
    setattr(world.space, field, [item for item in getattr(world.space, field) if item != key])
    world.space.save(update_fields=[field])
    route = "member-ticket-transfer-accept" if operation == "transfer" else "member-ticket-claim"
    before = retained(world.space)
    calls = block_all_preparation(monkeypatch)
    with no_writes(http=True):
        denied = clients[native].post(reverse(route, kwargs={"token": uuid4().hex}), {}, format="json")
    assert response_pair(denied) == (404, "claim_invalid"), denied.data
    assert calls == [] and retained(world.space) == before


@pytest.mark.parametrize("operation", ["transfer", "seat"])
@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("verified", [False, True])
def test_valid_bearer_still_requires_the_bound_verified_recipient(cold_event_world, operation, native, verified):
    world, row, _, clients, url = addressed(cold_event_world, operation)
    recipient = cold_event_world[4]
    recipient.email_verified_at = recipient.email_verified_at if verified else None
    if verified:
        recipient.email = "different-recipient@example.test"
    recipient.save(update_fields=["email", "email_verified_at"])
    with pii.prepare_documents(world.event.pk):
        pass  # An admitted bearer may prepare keys before locked recipient verification.
    before = retained(world.space)
    cache.clear()
    denied = clients[native].post(url, {}, format="json")
    assert response_pair(denied) == (403, "claim_email_mismatch"), denied.data
    assert retained(world.space) == before
    assert EventRegistration.objects.filter(event=world.event, member=recipient).count() == 0

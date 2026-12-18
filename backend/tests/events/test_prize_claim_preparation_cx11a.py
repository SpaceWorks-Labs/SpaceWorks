"""Real HTTP finance claims prepare before locks, without fixture-held custody."""
import json
from contextlib import contextmanager
from uuid import uuid4

import pytest
from django.apps import apps
from django.db import connection, transaction

from apps.encryption import preparation as pii_preparation
from apps.encryption.crypto import is_envelope
from apps.encryption.tenant_preparation import holds_tenant_key
from apps.events import services_write_boundary as boundary
from apps.events.credentials import preparation as credentials
from tests.events.route_helpers_cx11a_a2 import audits, command, send
from tests.events.test_prize_switch_session_order_cx11a import encrypted_pii, prize_world
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import no_domain_writes, response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]

DETAILS = {"holder_name": "Prize Winner", "upi_id": "winner@bank"}
PAN = "ABCDE1234F"


@pytest.fixture
def finance_world(encrypted_pii):
    space, client, _, rows = prize_world(False, encrypted_pii)
    claim = rows["claim"]
    claim.details, claim.pan = json.dumps(DETAILS), PAN
    claim.save(update_fields=["details", "pan"])
    stored = type(claim).objects.values_list("details", "pan").get(pk=claim.pk)
    assert all(is_envelope(value) for value in stored)
    # Only seeding uses custody contexts. Each HTTP request must prepare its own.
    encrypted_pii.close()
    assert connection.get_autocommit() and not connection.in_atomic_block
    assert credentials._held.get() is None
    assert not pii_preparation.active_preparation()
    assert not holds_tenant_key(space.pk)
    assert boundary._held.get() is None
    return space, client, rows


def observe_preparation(monkeypatch, space, event):
    entries = []
    real_tenants = pii_preparation.prepare_tenants
    real_credentials = credentials.prepare_event_credentials
    real_boundary = boundary.write_boundary

    @contextmanager
    def tenants(ids, **options):
        if not pii_preparation.active_preparation():
            assert connection.get_autocommit() and not connection.in_atomic_block
            entries.append(("pii", tuple(ids)))
        with real_tenants(ids, **options):
            yield

    @contextmanager
    def event_credentials(ids):
        if credentials._held.get() is None:
            assert connection.get_autocommit() and not connection.in_atomic_block
            entries.append(("credentials", tuple(ids)))
        with real_credentials(ids):
            yield

    @contextmanager
    def write_boundary(*args, **kwargs):
        assert connection.get_autocommit() and not connection.in_atomic_block
        assert boundary._held.get() is None
        assert pii_preparation.active_preparation()
        assert event.pk in credentials._held.get()
        assert holds_tenant_key(space.pk)
        entries.append(("boundary", event.pk))
        with real_boundary(*args, **kwargs):
            yield

    monkeypatch.setattr(pii_preparation, "prepare_tenants", tenants)
    monkeypatch.setattr(credentials, "prepare_event_credentials", event_credentials)
    monkeypatch.setattr(boundary, "write_boundary", write_boundary)
    return entries


@pytest.mark.parametrize("operation", ["reveal", "verify"])
def test_http_claim_prepares_before_write_boundary_and_preserves_replay(finance_world, monkeypatch, operation):
    space, client, rows = finance_world
    event, share, claim, actor = rows["event"], rows["share"], rows["claim"], rows["role"].member
    entries = observe_preparation(monkeypatch, space, event)
    kwargs = {"pk": event.pk, "share_id": share.pk}
    body = command(1, **({"reason_code": "pay_winner"} if operation == "reveal" else {}))
    route = "admin-prize-claim-" + operation
    action = "event.prize.claim_" + ("revealed" if operation == "reveal" else "verified")
    expected = ({"share_id": share.pk, "country": "IN", "method": "upi", "details": DETAILS, "pan": PAN}
                if operation == "reveal" else {"share_id": share.pk, "version": 2, "state": "verified",
                    "country": "IN", "method": "upi", "masked_details": "\u2022" * 4 + "bank",
                    "pan_masked": "\u2022" * 6 + "234F", "verified": True})
    receipt = apps.get_model("events", "EventCommandReceipt").objects.filter(
        event=event, actor=actor, operation_uuid=body["operation_id"])
    paid_before = list(apps.get_model("events", "HackathonPrizePayout").objects.filter(event=event).values())
    for attempt in (1, 2):
        assert connection.get_autocommit() and not connection.in_atomic_block
        response = send(client, route, kwargs, body)
        assert response_pair(response) == (200, None)
        assert response.data == expected
        assert entries == [("pii", (space.pk,)), ("credentials", (event.pk,)), ("boundary", event.pk)] * attempt
        assert boundary._held.get() is None
        assert credentials._held.get() is None
        assert not pii_preparation.active_preparation() and not holds_tenant_key(space.pk)
        # The receipt binds the operation; every sensitive reveal is authorised and audited again.
        assert audits(space, actor, action).count() == (attempt if operation == "reveal" else 1)
        assert receipt.count() == 1
        assert receipt.get().response_reference == ({"claim_id": claim.pk} if operation == "reveal" else expected)
        saved = type(claim).objects.values("version", "verified_by_id", "verified_at", "cleared_at").get(pk=claim.pk)
        assert saved["version"] == (1 if operation == "reveal" else 2)
        assert saved["verified_by_id"] == (None if operation == "reveal" else actor.pk)
        assert (saved["verified_at"] is not None) == (operation == "verify")
        assert saved["cleared_at"] is None
        assert list(apps.get_model("events", "HackathonPrizePayout").objects.filter(event=event).values()) == paid_before
    expected_meta = {"event_id": event.pk, "share_id": share.pk}
    if operation == "reveal":
        expected_meta["reason_code"] = "pay_winner"
    assert list(audits(space, actor, action).values_list("meta", flat=True)) == [expected_meta] * (
        2 if operation == "reveal" else 1)
    assert all(is_envelope(value) for value in type(claim).objects.values_list("details", "pan").get(pk=claim.pk))


@pytest.mark.parametrize("operation", ["reveal", "verify"])
@pytest.mark.parametrize("key", ["events", "events.prize_payouts", "events.prize_claims"])
def test_disabled_claim_refuses_before_preparation_and_restores(finance_world, monkeypatch, operation, key):
    space, client, rows = finance_world
    kwargs = {"pk": rows["event"].pk, "share_id": rows["share"].pk}
    body = command(1, **({"reason_code": "pay_winner"} if operation == "reveal" else {}))
    route = "admin-prize-claim-" + operation
    first = send(client, route, kwargs, body)
    assert response_pair(first) == (200, None)
    from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot
    kept = domain_snapshot()
    field, original = disable(space, key)

    def forbidden(*args, **kwargs):
        pytest.fail("A disabled claim must refuse before preparing or entering a write boundary.")

    with monkeypatch.context() as patch:
        patch.setattr(pii_preparation, "prepare_tenants", forbidden)
        patch.setattr(credentials, "prepare_event_credentials", forbidden)
        patch.setattr(boundary, "write_boundary", forbidden)
        for attempt in (body, {**body, "operation_id": str(uuid4())}):
            with no_domain_writes():
                denied = send(client, route, kwargs, attempt)
            assert response_pair(denied) == (
                404, ("module_disabled" if key == "events" else "feature_disabled") if operation == "reveal" else "not_found",
            )
    restore(space, field, original)
    assert domain_snapshot() == kept
    again = send(client, route, kwargs, body)
    assert response_pair(again) == (200, None)
    assert again.data == first.data
    action = "event.prize.claim_" + ("revealed" if operation == "reveal" else "verified")
    assert audits(space, rows["role"].member, action).count() == (2 if operation == "reveal" else 1)


def test_claim_commit_callback_acquires_fresh_boundary_and_fences(finance_world, monkeypatch):
    from apps.encryption import account_write_fence
    from apps.events import programme_locks

    space, client, rows = finance_world
    event, share, actor = rows["event"], rows["share"], rows["role"].member
    kwargs = {"pk": event.pk, "share_id": share.pk}
    real_boundary, real_fences = boundary.write_boundary, boundary.fences
    entries, completed = [], []
    armed = False

    def after_commit():
        assert connection.get_autocommit() and not connection.in_atomic_block
        assert boundary._held.get() is None
        assert programme_locks._scopes.get() is None
        assert account_write_fence._held.get() is None
        revealed = send(client, "admin-prize-claim-reveal", kwargs, command(2, reason_code="pay_winner"))
        assert response_pair(revealed) == (200, None)
        assert revealed.data == {"share_id": share.pk, "country": "IN", "method": "upi",
                                 "details": DETAILS, "pan": PAN}
        completed.append(True)

    @contextmanager
    def fresh_fences(*, tenant_ids, account_ids, nowait=False):
        assert connection.in_atomic_block
        assert programme_locks._scopes.get() is None
        assert account_write_fence._held.get() is None
        with real_fences(tenant_ids=tenant_ids, account_ids=account_ids, nowait=nowait):
            for account_id in account_ids:
                account_write_fence.assert_account_fence_held(account_id)
            entries.append(("fences", tuple(tenant_ids)))
            yield

    @contextmanager
    def write_boundary(*args, **kwargs):
        nonlocal armed
        assert boundary._held.get() is None
        with real_boundary(*args, **kwargs):
            entries.append(("boundary", event.pk))
            if not armed:
                armed = True
                transaction.on_commit(after_commit)
            yield

    monkeypatch.setattr(boundary, "write_boundary", write_boundary)
    monkeypatch.setattr(boundary, "fences", fresh_fences)
    verified = send(client, "admin-prize-claim-verify", kwargs, command(1))
    assert response_pair(verified) == (200, None)
    assert (verified.data["state"], verified.data["version"], verified.data["verified"]) == ("verified", 2, True)
    assert completed == [True]
    assert entries == [("fences", (space.pk,)), ("boundary", event.pk)] * 2
    assert audits(space, actor, "event.prize.claim_verified").count() == 1
    assert audits(space, actor, "event.prize.claim_revealed").count() == 1
    assert boundary._held.get() is None and account_write_fence._held.get() is None

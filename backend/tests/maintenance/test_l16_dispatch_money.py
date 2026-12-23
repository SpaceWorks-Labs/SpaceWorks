"""L16 (#98, C-4, C-5, #94, Q-T3): dispatch, consent, parts, quote, approval and payout."""

from decimal import Decimal

import pytest

from apps.maintenance.models import IssueReport, RepairPart, TechnicianDispatch
from apps.maintenance.repairs import optin, services_issues as svc
from apps.payments.models_ledger_entries import LedgerEntry
from apps.procurement.models import ToBuyItem
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed, SourceMigrationGateUnavailable
from tests.maintenance.l16_helpers import external, in_house, switch, world
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def _suspend_in_race(space):
    from django.db import transaction
    from apps.core.lock_order import lock_makerspace
    from apps.makerspaces.models import Makerspace

    with transaction.atomic():
        locked = lock_makerspace(space.pk, role="write", no_key=True)
        assert Makerspace.objects.filter(pk=locked.pk, lifecycle_state=Makerspace.LifecycleState.ACTIVE).update(
            lifecycle_state=Makerspace.LifecycleState.SUSPENDED,
        ) == 1


def opened(w, subject_type="inventory_product", subject=None):
    return svc.open_issue(w.manager, w.space, subject_type=subject_type, subject=subject or w.product,
                          title="Broken handle")


def test_dispatch_emails_records_each_send_and_assigns_the_technicians(django_capture_on_commit_callbacks):
    w = world("l16-disp")
    issue, contact = opened(w), external(w)
    with django_capture_on_commit_callbacks(execute=True):
        response = authenticated_client(w.manager).post(f"/api/v1/admin/issues/{issue.pk}/dispatch",
                                                        {"contact_ids": [contact.pk], "note": "Urgent"}, format="json")
    assert response.status_code == 200, response.content
    row = TechnicianDispatch.objects.get(issue=issue)
    assert (row.channel, row.status, row.sent_by_id) == ("email", "delivered", w.manager.pk)
    assert row.provider_message_id.startswith("email:")
    # The mail leaves after commit, so the answer says waiting and the outbox reports the delivery back.
    assert response.json()["dispatches"][0]["status"] == "queued"
    assert response.json()["state"] == "assigned" and response.json()["dispatches"][0]["contact_name"] == contact.name
    assert "ravi@example.test" not in response.content.decode()


def test_chat_needs_the_opt_in_and_a_failed_send_is_recorded_not_raised():
    w = world("l16-consent")
    issue, contact = opened(w), external(w, channels=["email", "telegram"])
    client = authenticated_client(w.manager)
    refused = client.post(f"/api/v1/admin/issues/{issue.pk}/dispatch",
                          {"contact_ids": [contact.pk], "channels": ["telegram"]}, format="json")
    assert refused.status_code == 409 and refused.json()["code"] == "technician_no_consent"
    assert not TechnicianDispatch.objects.exists()
    link = optin.create_link(w.manager, contact)
    token = link["telegram_start"].split()[-1]
    assert optin.telegram_start(token, 424242) and not optin.telegram_start("nope", 1)
    contact.refresh_from_db()
    assert contact.telegram_chat_id == "424242" and contact.telegram_opted_in_at
    switch(w.space, off=())
    w.space.enabled_modules = [key for key in w.space.enabled_modules if key != "telegram"]
    w.space.save(update_fields=["enabled_modules"])
    sent = client.post(f"/api/v1/admin/issues/{issue.pk}/dispatch",
                       {"contact_ids": [contact.pk], "channels": ["telegram"]}, format="json")
    assert sent.status_code == 200
    assert TechnicianDispatch.objects.get(issue=issue, channel="telegram").status == "failed"


@pytest.fixture(params=["fresh", "telegram_consumed", "legacy"])
def technician_opt_in(request):
    from hashlib import sha256

    w = world("l16-optin")
    contact = external(w)
    token = optin.create_link(w.manager, contact)["telegram_start"].split()[-1]
    consumed = request.param == "telegram_consumed"
    if consumed:
        assert optin.telegram_start(token, 424242) is True
    elif request.param == "legacy":
        contact.opt_in_digest = sha256(token.encode()).hexdigest()
        contact.save(update_fields=["opt_in_digest"])
    return w, contact, token, consumed


@pytest.mark.django_db(transaction=True)
def test_the_web_opt_in_records_whatsapp_and_sms_consent(technician_opt_in):
    from rest_framework.test import APIClient

    _, contact, token, consumed = technician_opt_in
    url = f"/api/v1/public/technician-opt-in/{token}"
    client = APIClient()
    page = client.get(url)
    assert (page.status_code, page.json().get("code"), page.json()["technician_name"]) == (200, None, contact.name)
    assert page.json()["consent"] == {"email": True, "telegram": consumed, "whatsapp": False, "sms": False}
    assert "phone" not in page.json() and "email" not in str(page.json()["technician_name"])
    accepted = client.post(url, {"channels": ["sms"]}, format="json")
    assert (accepted.status_code, accepted.json().get("code"), accepted.json()["consent"]["sms"]) == (200, None, True)
    contact.refresh_from_db()
    assert contact.sms_opted_in_at is not None
    assert set(contact.channels) == ({"email", "sms", "telegram"} if consumed else {"email", "sms"})
    missing = client.get("/api/v1/public/technician-opt-in/wrong")
    assert (missing.status_code, missing.json()["code"]) == (404, "opt_in_invalid")


@pytest.mark.django_db(transaction=True)
def test_fresh_technician_link_can_bind_telegram_again_with_existing_consent():
    from rest_framework.test import APIClient

    w = world("l16-optin-rebind")
    contact = external(w)
    old_link = optin.create_link(w.manager, contact)["telegram_start"]
    assert optin.telegram_start(old_link.split()[-1], 424242) is True
    contact.refresh_from_db()
    command = optin.create_link(w.manager, contact)["telegram_start"]
    token = command.split()[-1]
    client, url = APIClient(), f"/api/v1/public/technician-opt-in/{token}"

    fresh = client.get(url)
    assert (fresh.status_code, fresh.data.get("code"), fresh.data["consent"]["telegram"],
            fresh.data["telegram_start"]) == (200, None, True, command)
    assert optin.telegram_start(token, 525252) is True
    contact.refresh_from_db()
    assert contact.telegram_chat_id == "525252"
    consumed = client.get(url)
    assert (consumed.status_code, consumed.data.get("code"), consumed.data) == (
        200, None, {**fresh.data, "telegram_start": None},
    )


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(("space_state", "signed_in"), [
    pytest.param("archived", False, id="archived"),
    pytest.param("suspended", False, id="suspended-anonymous"),
    pytest.param("suspended", True, id="suspended-space-manager"),
])
def test_unservable_technician_opt_in_is_concealed_like_a_missing_link(technician_opt_in, space_state, signed_in):
    from uuid import uuid4

    from django.utils import timezone
    from rest_framework.test import APIClient

    from apps.audit.models import AuditLog
    from apps.makerspaces.models import Makerspace
    from tests.stage4.helpers import bearer_client

    w, contact, token, consumed = technician_opt_in
    client = bearer_client(w.manager) if signed_in else APIClient()
    space = Makerspace.objects.filter(pk=w.space.pk)
    if space_state == "archived":
        space.update(archived_at=timezone.now())
    else:
        space.update(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)
    audits = AuditLog.objects.filter(makerspace=w.space)
    audit_ids = set(audits.values_list("pk", flat=True))
    prefix = "/api/v1/public/technician-opt-in/"
    missing_url = prefix + uuid4().hex
    body = {"channels": ["sms"]}
    for send in (client.get, lambda url: client.post(url, body, format="json")):
        missing = send(missing_url)
        assert (missing.status_code, missing.json()["code"]) == (404, "opt_in_invalid")
        refused = send(prefix + token)
        assert (refused.status_code, refused.json()["code"], refused.content) == (
            404, "opt_in_invalid", missing.content)
    contact.refresh_from_db()
    assert contact.sms_opted_in_at is None
    assert contact.whatsapp_opted_in_at is None
    assert set(contact.channels) == ({"email", "telegram"} if consumed else {"email"})
    assert audits.filter(action="technician.opted_in").count() == int(consumed)
    assert set(audits.values_list("pk", flat=True)) == audit_ids


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("signed_in", [False, True], ids=["anonymous", "space-manager"])
@pytest.mark.parametrize("method", ["GET", "POST"])
def test_technician_opt_in_conceals_suspension_after_target_resolution(monkeypatch, signed_in, method):
    from uuid import uuid4

    from rest_framework.test import APIClient

    from apps.audit.models import AuditLog
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration import middleware
    from tests.stage4.helpers import bearer_client

    w = world("l16-optin-suspend-race")
    contact = external(w)
    token = optin.create_link(w.manager, contact)["telegram_start"].split()[-1]
    client = bearer_client(w.manager) if signed_in else APIClient()
    audits = AuditLog.objects.filter(makerspace=w.space)
    audit_ids = set(audits.values_list("pk", flat=True))
    resolve_targets = middleware.resolve_tenant_targets

    def suspend_after_resolution(request, match, declaration):
        targets = resolve_targets(request, match, declaration)
        if match.url_name == "public-technician-opt-in" and match.kwargs["token"] == token:
            assert targets == {w.space.pk}
            _suspend_in_race(w.space)
        return targets

    def request_opt_in(link_token):
        url = f"/api/v1/public/technician-opt-in/{link_token}"
        if method == "GET":
            return client.get(url)
        return client.post(url, {"channels": ["sms"]}, format="json")

    monkeypatch.setattr(middleware, "resolve_tenant_targets", suspend_after_resolution)
    refused = request_opt_in(token)
    missing = request_opt_in(uuid4().hex)
    assert (missing.status_code, missing.json()["code"]) == (404, "opt_in_invalid")
    assert (refused.status_code, refused.json()["code"], refused.content) == (404, "opt_in_invalid", missing.content)
    w.space.refresh_from_db()
    assert w.space.lifecycle_state == Makerspace.LifecycleState.SUSPENDED
    contact.refresh_from_db()
    assert (contact.sms_opted_in_at, contact.whatsapp_opted_in_at, contact.telegram_opted_in_at) == (None, None, None)
    assert contact.channels == ["email"]
    assert set(audits.values_list("pk", flat=True)) == audit_ids


@pytest.mark.django_db(transaction=True)
def test_technician_opt_in_options_has_metadata_parity_during_suspension(monkeypatch):
    from uuid import uuid4

    from rest_framework.test import APIClient

    from apps.makerspaces.models import Makerspace
    from apps.maintenance.repairs.views_public import TechnicianOptInView
    from apps.tenant_migration import middleware

    w = world("l16-optin-options-race")
    contact = external(w)
    token = optin.create_link(w.manager, contact)["telegram_start"].split()[-1]
    resolve_targets = middleware.resolve_tenant_targets
    options = TechnicianOptInView.options

    def suspend():
        _suspend_in_race(w.space)

    def suspend_after_resolution(request, match, declaration):
        targets = resolve_targets(request, match, declaration)
        if match.url_name == "public-technician-opt-in" and match.kwargs["token"] == token:
            assert targets == {w.space.pk}
            suspend()
        return targets

    def suspend_before_metadata(view, request, **kwargs):
        # With metadata dispatched directly, make the same change just before DRF renders it.
        if kwargs["token"] == token:
            suspend()
        return options(view, request, **kwargs)

    monkeypatch.setattr(middleware, "resolve_tenant_targets", suspend_after_resolution)
    monkeypatch.setattr(TechnicianOptInView, "options", suspend_before_metadata)
    client, prefix = APIClient(), "/api/v1/public/technician-opt-in/"
    known = client.options(prefix + token)
    missing = client.options(prefix + uuid4().hex)
    assert (missing.status_code, missing.data.get("code")) == (200, None)
    assert (known.status_code, known.data.get("code"), known["Allow"], known.content) == (
        200, None, missing["Allow"], missing.content,
    )
    w.space.refresh_from_db()
    assert w.space.lifecycle_state == Makerspace.LifecycleState.SUSPENDED


@pytest.mark.django_db(transaction=True)
def test_technician_opt_in_rechecks_archive_when_locking_the_makerspace(monkeypatch):
    from django.utils import timezone
    from rest_framework.exceptions import NotFound

    from apps.audit.models import AuditLog
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration import gate_runtime

    w = world("l16-optin-archive-race")
    contact = external(w)
    token = optin.create_link(w.manager, contact)["telegram_start"].split()[-1]
    assert_write_allowed = gate_runtime.assert_write_allowed

    def archive_before_lock(makerspace_id):
        assert_write_allowed(makerspace_id)
        assert makerspace_id == w.space.pk
        assert Makerspace.objects.filter(pk=makerspace_id).update(archived_at=timezone.now()) == 1

    monkeypatch.setattr(gate_runtime, "assert_write_allowed", archive_before_lock)
    with pytest.raises(NotFound) as missing:
        optin.accept("missing", ["sms"])
    with pytest.raises(NotFound) as refused:
        optin.accept(token, ["sms"])
    assert (refused.value.status_code, refused.value.detail["code"], refused.value.detail) == (
        404, "opt_in_invalid", missing.value.detail,
    )
    contact.refresh_from_db()
    assert (contact.sms_opted_in_at, contact.channels) == (None, ["email"])
    assert AuditLog.objects.filter(makerspace=w.space, action="technician.opted_in").count() == 0


@pytest.mark.django_db(transaction=True)
def test_technician_opt_in_rechecks_read_only_after_acquiring_the_makerspace_lock():
    from concurrent.futures import ThreadPoolExecutor

    from django.db import connection, connections, transaction
    from django.utils import timezone
    from rest_framework.test import APIClient

    from apps.audit.models import AuditLog
    from apps.core.lock_order import lock_makerspace
    from apps.space_controls.models import SpaceControlState

    w = world("l16-optin-read-only-race")
    contact = external(w)
    token = optin.create_link(w.manager, contact)["telegram_start"].split()[-1]
    client, prefix = APIClient(), "/api/v1/public/technician-opt-in/"
    body = {"channels": ["sms"]}
    missing = client.post(prefix + "missing", body, format="json")
    assert (missing.status_code, missing.data["code"]) == (404, "opt_in_invalid")
    audits = AuditLog.objects.filter(makerspace=w.space)
    audit_ids = set(audits.values_list("pk", flat=True))
    read_only_at = timezone.now()

    def mark_read_only():
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL statement_timeout = '5s'")
                space = lock_makerspace(w.space.pk, role="lock_only")
                SpaceControlState.objects.update_or_create(makerspace=space, defaults={
                    "read_only_at": read_only_at, "read_only_source": SpaceControlState.ReadOnlySource.MANUAL,
                })
        finally:
            connections.close_all()

    worker_started = False

    def commit_read_only_before_row_lock(execute, sql, params, many, context):
        nonlocal worker_started
        if not worker_started and 'FROM "makerspaces_makerspace"' in sql and "FOR NO KEY UPDATE" in sql:
            # The initial gate has passed. Commit before the request takes its makerspace lock.
            worker_started = True
            with ThreadPoolExecutor(max_workers=1) as worker:
                worker.submit(mark_read_only).result()
        return execute(sql, params, many, context)

    with connection.execute_wrapper(commit_read_only_before_row_lock):
        refused = client.post(prefix + token, body, format="json")
    assert worker_started
    assert (refused.status_code, refused.data["code"], refused.content) == (404, "opt_in_invalid", missing.content)
    assert SpaceControlState.objects.get(makerspace=w.space).read_only_at == read_only_at
    contact.refresh_from_db()
    assert (contact.sms_opted_in_at, contact.whatsapp_opted_in_at, contact.channels) == (None, None, ["email"])
    assert set(audits.values_list("pk", flat=True)) == audit_ids


@pytest.mark.django_db(transaction=True)
def test_technician_opt_in_acknowledges_committed_consent_after_suspension(monkeypatch):
    from django.db import connection
    from rest_framework.test import APIClient

    from apps.audit.models import AuditLog

    w = world("l16-optin-ack-race")
    contact = external(w)
    command = optin.create_link(w.manager, contact)["telegram_start"]
    token = command.split()[-1]
    accept = optin.accept

    def suspend_after_acceptance(token, channels):
        admitted = accept(token, channels)
        assert not connection.in_atomic_block
        _suspend_in_race(w.space)
        return admitted

    monkeypatch.setattr(optin, "accept", suspend_after_acceptance)
    client, url = APIClient(), f"/api/v1/public/technician-opt-in/{token}"
    accepted = client.post(url, {"channels": ["sms"]}, format="json")
    assert (accepted.status_code, accepted.data.get("code"), accepted.data) == (200, None, {
        "makerspace_name": w.space.name, "technician_name": contact.name, "has_phone": True,
        "telegram_start": command, "consent": {"email": True, "telegram": False, "whatsapp": False, "sms": True},
    })
    contact.refresh_from_db()
    assert contact.sms_opted_in_at is not None and contact.channels == ["email", "sms"]
    audit = AuditLog.objects.get(makerspace=w.space, action="technician.opted_in", target_id=str(contact.pk))
    assert audit.meta == {"contact_id": contact.pk, "channels": ["sms"]}
    hidden = client.get(url)
    assert (hidden.status_code, hidden.data["code"]) == (404, "opt_in_invalid")


@pytest.mark.parametrize("refusal", [SourceMigrationGateClosed, SourceMigrationGateUnavailable])
def test_technician_opt_in_conceals_late_source_gate_refusals(monkeypatch, refusal):
    from rest_framework.exceptions import NotFound

    from apps.audit.models import AuditLog
    from apps.tenant_migration import gate_runtime

    w = world("l16-optin-gate-refusal")
    contact = external(w)
    token = optin.create_link(w.manager, contact)["telegram_start"].split()[-1]

    def refuse_write(makerspace_id):
        assert makerspace_id == w.space.pk
        raise refusal("Refused by the source gate")

    monkeypatch.setattr(gate_runtime, "assert_write_allowed", refuse_write)
    with pytest.raises(NotFound) as missing:
        optin.accept("missing", ["sms"])
    with pytest.raises(NotFound) as refused:
        optin.accept(token, ["sms"])
    assert (refused.value.status_code, refused.value.detail["code"], refused.value.detail) == (
        404, "opt_in_invalid", missing.value.detail,
    )
    contact.refresh_from_db()
    assert (contact.sms_opted_in_at, contact.channels) == (None, ["email"])
    assert AuditLog.objects.filter(makerspace=w.space, action="technician.opted_in").count() == 0


def test_parts_used_leave_stock_through_availability_and_parts_needed_become_to_buy_rows():
    w = world("l16-parts")
    issue = opened(w)
    svc.assign(w.manager, issue, contact=in_house(w))
    tech = authenticated_client(w.tech)
    used = tech.post(f"/api/v1/admin/issues/{issue.pk}/parts",
                     {"kind": "used", "product_id": w.product.pk, "quantity": 2}, format="json")
    assert used.status_code == 200, used.content
    w.product.refresh_from_db()
    assert w.product.available_quantity == 3
    needed = tech.post(f"/api/v1/admin/issues/{issue.pk}/parts", {"kind": "needed", "name": "Handle", "quantity": 1},
                       format="json")
    assert needed.status_code == 200
    part = RepairPart.objects.get(issue=issue, kind="needed")
    assert ToBuyItem.objects.filter(pk=part.to_buy_item_id, kind="hardware", makerspace=w.space).exists()
    switch(w.space, off=("inventory.tobuy",))
    tech.post(f"/api/v1/admin/issues/{issue.pk}/parts", {"kind": "needed", "name": "Screw", "quantity": 4},
              format="json")
    assert RepairPart.objects.get(issue=issue, name="Screw").to_buy_item_id is None


def test_quote_approval_by_the_area_manager_then_payout_through_the_ledger_only():
    w = world("l16-money")
    issue, contact = opened(w), external(w)
    svc.assign(w.manager, issue, contact=in_house(w))
    tech = authenticated_client(w.tech)
    assert tech.post(f"/api/v1/admin/issues/{issue.pk}/quote",
                     {"amount": "450.00", "currency": "inr", "contact_id": contact.pk}, format="json").status_code == 200
    manager = authenticated_client(w.manager)
    early = manager.post(f"/api/v1/admin/issues/{issue.pk}/payout", {"amount": "450", "method": "cash"},
                         format="json")
    assert early.status_code == 409 and early.json()["code"] == "quote_not_approved"
    assert tech.post(f"/api/v1/admin/issues/{issue.pk}/approve", {"approve": True}, format="json").status_code == 403
    assert authenticated_client(w.im).post(f"/api/v1/admin/issues/{issue.pk}/approve", {"approve": True},
                                           format="json").status_code == 200
    assert tech.post(f"/api/v1/admin/issues/{issue.pk}/payout", {"amount": "450", "method": "cash"},
                     format="json").status_code == 403
    paid = manager.post(f"/api/v1/admin/issues/{issue.pk}/payout",
                        {"amount": "450.00", "method": "upi", "reference": "UPI-1"}, format="json")
    assert paid.status_code == 200, paid.content
    entry = LedgerEntry.objects.get(pk=IssueReport.objects.get(pk=issue.pk).payout_entry_id)
    assert (entry.kind, entry.domain, entry.category, entry.source_kind, entry.amount) == (
        "expense", "inventory", "repair", "repairs.payout", Decimal("450.00"))
    assert entry.counterparty == contact.name
    again = manager.post(f"/api/v1/admin/issues/{issue.pk}/payout", {"amount": "450", "method": "upi"},
                         format="json")
    assert again.status_code == 409 and LedgerEntry.objects.filter(source_kind="repairs.payout").count() == 1


def test_a_machine_payout_is_tagged_with_its_machine_type():
    w = world("l16-money-mt")
    issue = opened(w, "machine", w.machine)
    svc.assign(w.manager, issue, myself=True)
    client = authenticated_client(w.manager)
    client.post(f"/api/v1/admin/issues/{issue.pk}/quote", {"amount": "10", "currency": "usd"}, format="json")
    client.post(f"/api/v1/admin/issues/{issue.pk}/approve", {"approve": True}, format="json")
    assert client.post(f"/api/v1/admin/issues/{issue.pk}/payout", {"amount": "10", "method": "cash"},
                       format="json").status_code == 200
    entry = LedgerEntry.objects.get(source_kind="repairs.payout")
    assert (entry.domain, entry.machine_type_id) == ("machines", w.kind.pk)

"""Billing wording and contacts keep platform ownership and tenant boundaries."""
from datetime import datetime, timedelta, timezone as dt_timezone

import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.integrations.delivery_content import content
from apps.integrations.models import EmailLog
from apps.managed_hosting import billing_notices
from apps.managed_hosting.billing_notice_templates import validate
from apps.managed_hosting.models import PlatformHostingBillingSettings, HostingInvoice
from tests.accounts.account_factories import make_staff
from tests.accounts.reauth_helpers import force_recent_authenticate, session_token
from tests.managed_hosting.test_billing_notifications import billing_world  # noqa: F401
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_platform]


def test_tenant_contact_edit_requires_reauth_current_authority_and_exact_scope(billing_world):
    b = billing_world
    client = APIClient()
    url = f"/api/v1/admin/makerspace/{b.space.pk}/hosting-invoices"
    body = {"invoice_id": b.invoice.pk, "billing_contact_ids": [b.manager.pk]}
    client.force_authenticate(b.manager, token=session_token(b.manager))
    response = client.patch(url, body, format="json")
    assert (response.status_code, response.data["code"]) == (403, "recent_reauth_required")
    force_recent_authenticate(client, b.manager)
    response = client.patch(url, body, format="json")
    assert response.status_code == 200, response.data
    assert response.data["billing_contact_ids"] == [b.manager.pk]
    assert {row["id"] for row in response.data["billing_contact_options"]} == {b.manager.pk}
    assert client.patch(url, body, format="json").status_code == 200
    assert AuditLog.objects.filter(action="managed_hosting.billing_contacts_updated", target_id=str(b.invoice.pk)).count() == 1
    other = make_space("foreign-billing-contact")
    foreign = make_staff(other, username="foreign-billing-manager")
    response = client.patch(url, {**body, "billing_contact_ids": [foreign.pk]}, format="json")
    assert response.status_code == 400
    assert response.data["billing_contact_ids"].code == "invalid"
    force_recent_authenticate(client, foreign)
    response = client.patch(url, body, format="json")
    assert (response.status_code, response.data["code"]) == (404, "not_found")
    b.invoice.refresh_from_db()
    assert b.invoice.billing_contact_ids == [b.manager.pk]


def test_operator_and_tenant_variants_are_separate_and_validated(billing_world):
    b = billing_world
    settings = PlatformHostingBillingSettings.load()
    settings.notice_templates = validate({"tenant": {"issued": {"subject": "Your invoice {number}", "body": "Tenant {amount} {currency}"}},
                                          "operator": {"issued": {"subject": "Operator invoice {number}", "body": "Operator {amount} {currency}"}}})
    settings.save(update_fields=["notice_templates"])
    for user, prefix in [(b.manager, "Tenant"), (b.operator, "Operator")]:
        log = EmailLog.objects.get(source_kind=billing_notices.SOURCE, event="hosting_invoice_issued", recipient=user)
        assert billing_notices.prepare(log) is True
        assert content(log).text_body == prefix + " 123.45 INR"
    from rest_framework.exceptions import ValidationError
    for invalid in [{"tenant": {"operator": {}}}, {"paid": {"body": "{number.__class__}"}},
                    {"paid": {"body": "{amount!r}"}}, {"paid": {"body": " "}}]:
        with pytest.raises(ValidationError) as exc:
            validate(invalid)
        assert exc.value.status_code == 400
        assert exc.value.get_codes() == ["invalid"]


def test_missed_tick_sends_latest_milestone_once_and_never_moves_money(billing_world):
    b = billing_world
    HostingInvoice.objects.filter(pk=b.invoice.pk).update(created_at=b.invoice.created_at - timedelta(days=60))
    when = datetime(2026, 11, 26, 12, tzinfo=dt_timezone.utc)  # overdue day 10 -> latest day 8
    billing_notices.sweep(when)
    billing_notices.sweep(when)
    receipts = AuditLog.objects.filter(action=billing_notices.ACTION, meta__kind="overdue")
    assert receipts.count() == 1
    assert receipts.get().meta["revision"].endswith(":overdue:8")
    b.invoice.refresh_from_db()
    assert (b.invoice.status, b.invoice.receipts.count()) == ("open", 0)


def test_read_only_settlement_keeps_receipt_notice(billing_world):
    from apps.managed_hosting import online
    from apps.space_controls.write_policy import permitted, BOTH
    from apps.tenant_migration.gate_runtime import tenant_write
    b = billing_world
    # Use the same permitted settlement boundary as the signed callback.
    from apps.space_controls.services_access import set_read_only
    from apps.space_controls.models import SpaceControlState
    set_read_only(b.operator, b.space.pk, "Hosting receipt regression")
    assert SpaceControlState.objects.get(makerspace=b.space).read_only_at is not None
    with permitted(BOTH), tenant_write(b.space.pk):
        assert online.settle({"invoice_id": b.invoice.pk, "method": "online_stripe", "reference": "settled-readonly",
                              "amount_minor": b.invoice.amount_minor, "currency": b.invoice.currency}) is True
    assert EmailLog.objects.filter(source_kind=billing_notices.SOURCE, event="hosting_invoice_paid").count() == 2


@pytest.mark.parametrize("ids,code", [(list(range(1, 52)), "max_length"), ([-1], "min_value"), ([True], "invalid")])
def test_billing_contact_boundary_refusals_keep_the_invoice(billing_world, ids, code):
    b = billing_world
    client = APIClient()
    force_recent_authenticate(client, b.manager)
    response = client.patch(f"/api/v1/admin/makerspace/{b.space.pk}/hosting-invoices",
        {"invoice_id": b.invoice.pk, "billing_contact_ids": ids}, format="json")
    assert response.status_code == 400
    errors = response.data["billing_contact_ids"]
    error = errors[0] if isinstance(errors, list) else next(iter(errors.values()))[0]
    assert error.code == code
    b.invoice.refresh_from_db()
    assert b.invoice.billing_contact_ids == []


@pytest.mark.django_db(transaction=True)
def test_competing_offline_and_verified_provider_settlement_keep_one_receipt_and_notice(billing_world):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from django.db import connections
    from apps.managed_hosting import billing, online
    from apps.managed_hosting.models import HostingInvoiceReceipt
    from apps.space_controls.errors import SpaceControlConflict
    b = billing_world
    start = Barrier(2)
    def settle(provider):
        try:
            start.wait(timeout=10)
            if provider:
                result = online.settle({"invoice_id": b.invoice.pk, "method": "online_stripe", "reference": "concurrent-provider",
                    "amount_minor": b.invoice.amount_minor, "currency": b.invoice.currency})
                return "paid" if result else "already_settled"
            try:
                billing.record_payment(b.operator, b.invoice.pk, method="cash", reference="concurrent-cash",
                                       received_on=b.invoice.due_on)
                return "paid"
            except SpaceControlConflict as exc:
                assert exc.status_code == 409
                assert exc.detail["code"] == "invoice_not_open"
                return "already_settled"
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(settle, provider) for provider in (False, True)]
        assert sorted(result.result(timeout=15) for result in results) == ["already_settled", "paid"]
    assert HostingInvoiceReceipt.objects.filter(invoice=b.invoice).count() == 1
    assert AuditLog.objects.filter(action=billing_notices.ACTION, meta__kind="paid", target_id=str(b.invoice.pk)).count() == 1
    logs = EmailLog.objects.filter(source_kind=billing_notices.SOURCE, event="hosting_invoice_paid")
    assert set(logs.values_list("recipient_id", flat=True)) == {b.manager.pk, b.operator.pk}
    assert logs.count() == 2

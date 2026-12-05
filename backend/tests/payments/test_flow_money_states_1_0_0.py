"""FLOW-MONEY 1.0.0 (decisions 1122/1123): ledger routes by state that no earlier suite drove.

Each function is cited by ``tests/flows/matrix_money.py``; keep names stable. Refusals re-read the rows they refused.
"""
import pytest

from apps.audit.models import AuditLog
from apps.payments.models import ManualSettlement, Payment, PaymentPayLink
from tests.payments.test_reconciliation import payment as booking_charge
from tests.return_helpers import authenticated_client, make_member, make_space, settlement_payload

pytestmark = pytest.mark.django_db
REFUSED = (400, 404, 409)


def _row(pk):
    return Payment.objects.filter(pk=pk).values().get()


def test_bulk_routes_settle_each_charge_once_and_refuse_a_terminal_one():
    space = make_space("fm-bulk")
    manager = make_member("fm-bulk-manager", space)
    api = authenticated_client(manager)
    base = f"/api/v1/admin/makerspace/{space.pk}/payments/bulk"
    a = booking_charge(space, manager, Payment.SubjectType.BOOKING, 1)
    b = booking_charge(space, manager, Payment.SubjectType.BOOKING, 2)
    # pending: waived in bulk, once
    assert api.post(f"{base}/waive", {"ids": [a.pk]}, format="json").status_code == 200
    a.refresh_from_db()
    assert a.status == Payment.Status.WAIVED
    # waived (terminal): neither bulk route can touch it again, and the batch is all-or-nothing
    snapshot = _row(a.pk)
    again = api.post(f"{base}/waive", {"ids": [a.pk]}, format="json")
    assert again.status_code in REFUSED
    mixed = api.post(f"{base}/mark-offline", {"ids": [b.pk, a.pk], **settlement_payload()}, format="json")
    assert mixed.status_code in REFUSED
    assert _row(a.pk) == snapshot
    b.refresh_from_db()
    assert b.status == Payment.Status.PENDING and not ManualSettlement.objects.filter(payment=b).exists()
    # pending: settled in bulk with exactly one receipt; a replay is refused and writes no second receipt
    assert api.post(f"{base}/mark-offline", {"ids": [b.pk], **settlement_payload()}, format="json").status_code == 200
    assert api.post(f"{base}/mark-offline", {"ids": [b.pk], **settlement_payload()}, format="json").status_code in REFUSED
    assert ManualSettlement.objects.filter(payment=b).count() == 1
    assert api.post(f"{base}/waive", {"ids": [b.pk]}, format="json").status_code in REFUSED
    b.refresh_from_db()
    assert b.status == Payment.Status.PAID_OFFLINE


def test_amend_settlement_by_state():
    space = make_space("fm-amend")
    manager = make_member("fm-amend-manager", space)
    api = authenticated_client(manager)
    pending = booking_charge(space, manager, Payment.SubjectType.BOOKING, 3)
    url = f"/api/v1/admin/makerspace/{space.pk}/payments/{pending.pk}"
    # pending: nothing to amend yet
    snapshot = _row(pending.pk)
    assert api.post(f"{url}/amend-settlement", settlement_payload(reference="early"), format="json").status_code in REFUSED
    assert _row(pending.pk) == snapshot and not ManualSettlement.objects.filter(payment=pending).exists()
    assert api.post(f"{url}/mark-offline", settlement_payload(reference="first"), format="json").status_code == 200
    # settled: amended twice, the chain keeps exactly one effective receipt and every earlier row survives
    assert api.post(f"{url}/amend-settlement", settlement_payload(reference="second"), format="json").status_code == 200
    assert api.post(f"{url}/amend-settlement", settlement_payload(reference="third"), format="json").status_code == 200
    rows = ManualSettlement.objects.filter(payment=pending)
    assert rows.count() == 3 and rows.filter(amended_by__isnull=True).count() == 1
    assert set(rows.values_list("reference", flat=True)) == {"first", "second", "third"}
    # waived: a charge nobody paid has no receipt to amend
    waived = booking_charge(space, manager, Payment.SubjectType.BOOKING, 4)
    assert api.post(f"/api/v1/admin/makerspace/{space.pk}/payments/{waived.pk}/waive", format="json").status_code == 200
    assert api.post(f"/api/v1/admin/makerspace/{space.pk}/payments/{waived.pk}/amend-settlement",
                    settlement_payload(reference="x"), format="json").status_code in REFUSED
    assert not ManualSettlement.objects.filter(payment=waived).exists()


def test_staff_pay_link_by_state(settings):
    space = make_space("fm-link")
    space.enabled_features = sorted(set(space.enabled_features) | {"billing.pay_links"})
    space.save(update_fields=["enabled_features"])
    manager = make_member("fm-link-manager", space)
    api = authenticated_client(manager)
    charge = booking_charge(space, manager, Payment.SubjectType.BOOKING, 5)
    url = f"/api/v1/admin/makerspace/{space.pk}/payments/{charge.pk}/pay-link"
    # a charge that belongs to an account is paid by its owner signing in, never by a link
    refused = api.post(url, {}, format="json")
    assert refused.status_code == 409 and refused.json()["code"] in ("pay_link_has_account", "pay_link_not_staff_raised")
    assert not PaymentPayLink.objects.filter(payment=charge).exists()
    # settled: the link route refuses and writes nothing
    assert api.post(f"/api/v1/admin/makerspace/{space.pk}/payments/{charge.pk}/mark-offline", settlement_payload(),
                    format="json").status_code == 200
    closed = api.post(url, {}, format="json")
    assert closed.status_code == 409 and closed.json()["code"] == "payment_terminal"
    assert not PaymentPayLink.objects.filter(payment=charge).exists()
    assert not AuditLog.objects.filter(action="payment.pay_link_created", makerspace=space).exists()


def test_tax_settings_put_by_state():
    from apps.payments.models import MakerspaceTaxSettings

    space = make_space("fm-tax")
    manager = make_member("fm-tax-manager", space)
    other = make_member("fm-tax-inventory", space, membership_role="inventory_manager", role="requester")
    url = f"/api/v1/admin/makerspace/{space.pk}/billing/tax"
    api = authenticated_client(manager)
    # capability off: the policy cannot change, the row stays as it was
    refused = api.put(url, {"rate_bps": 500}, format="json")
    assert refused.status_code == 409 and refused.json()["code"] == "tax_not_enabled"
    assert not MakerspaceTaxSettings.objects.filter(makerspace=space, rate_bps=500).exists()
    space.enabled_features = sorted(set(space.enabled_features) | {"billing.tax"})
    space.save(update_fields=["enabled_features"])
    # capability on: a Space Manager changes it, audited once; other roles and bad values change nothing
    assert authenticated_client(other).put(url, {"rate_bps": 700}, format="json").status_code in (403, 404)
    assert api.put(url, {"rate_bps": 99999}, format="json").status_code == 400
    assert not MakerspaceTaxSettings.objects.filter(makerspace=space, rate_bps__in=(700, 99999)).exists()
    assert api.put(url, {"rate_bps": 500}, format="json").status_code == 200
    assert MakerspaceTaxSettings.objects.get(makerspace=space).rate_bps == 500
    assert AuditLog.objects.filter(action="payment.tax_settings_updated", makerspace=space).count() == 1

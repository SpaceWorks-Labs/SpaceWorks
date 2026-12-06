"""RECOVER-MONEY (decision 1217): role families and foreign ids on the ledger write routes, with REAL rows.

The earlier sweep (``test_flow_money_matrix_1_0_0``) cannot tell the roles apart on these routes (the object id is
validated before the permission check), so it proves nothing for them and compares codes by set membership. Here
every route gets a real row, every refusal is an EXACT (status, code) and re-reads that nothing was written, and the
foreign-space manager is compared with a missing id only after the HOME manager got a non-404 answer for the real id.
"""
import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.payments.models import LedgerEntry, Payment, PaymentClaim, RefundCase
from tests.accounts.account_factories import make_staff
from tests.payments.account_helpers import make_payer
from tests.payments.test_reconciliation import payment as booking_charge
from tests.return_helpers import authenticated_client, make_space, settlement_payload

pytestmark = pytest.mark.django_db

FAMILIES = ("inventory_manager", "handover", "machine_manager", "event_manager")
NOBODY = 987654
DENIED = (403, "permission_denied")
GONE = (404, "not_found")
ANON = (401, "not_authenticated")


def _world(slug, *features):
    space = make_space(slug)
    space.enabled_features = sorted(set(space.enabled_features or []) | set(features))
    space.save(update_fields=["enabled_features"])
    return {
        "space": space, "manager": make_staff(space, username=f"{slug}-m", password="x"),
        "foreign": make_staff(make_space(f"{slug}-o"), username=f"{slug}-f", password="x"),
        "families": {s: make_staff(space, username=f"{slug}-{s}", password="x", role_slug=s) for s in FAMILIES},
        "payer": make_payer(f"{slug}-p", space),
    }


def _send(user, method, url, body):
    from rest_framework.test import APIClient
    api = authenticated_client(user) if user is not None else APIClient()
    return getattr(api, method.lower())(url, body, format="json")


def _codes(response):
    data = response.json() if response.content else {}
    return response.status_code, data.get("code") if isinstance(data, dict) else None


def prove(world, method, url, ghost, body, *, home, holders=(), payer=DENIED, families=DENIED):
    """Refusals first (nothing may change), then the HOME manager succeeds, then foreign == missing."""
    writes = AuditLog.objects.count()
    seen = {slug: _codes(_send(person, method, url, body)) for slug, person in world["families"].items()
            if slug not in holders}
    seen["payer"] = _codes(_send(world["payer"], method, url, body))
    seen["signed out"] = _codes(_send(None, method, url, body))
    want = {slug: families for slug in world["families"] if slug not in holders}
    assert seen == {**want, "payer": payer, "signed out": ANON}, seen
    real, missing = _send(world["foreign"], method, url, body), _send(world["foreign"], method, ghost, body)
    assert (real.status_code, real.content) == (missing.status_code, missing.content)
    assert _codes(real) == GONE
    assert AuditLog.objects.count() == writes, "a refused call wrote an audit row"
    home_missing = _send(world["manager"], method, ghost, body)
    assert home_missing.status_code in (404, 400), home_missing.content
    answer = _send(world["manager"], method, url, body)
    assert answer.status_code == home, answer.content


def _ledger(world, number, paid=False):
    space, manager = world["space"], world["manager"]
    row = booking_charge(space, manager, Payment.SubjectType.BOOKING, number)
    if paid:
        from apps.payments.reconciliation import mark_offline
        from tests.return_helpers import settlement_details
        mark_offline(row, manager, settlement_details())
        row.refresh_from_db()
    return row


def _pay(world, tail, number, *, paid=False, body=None, home=200, **extra):
    base = f"/api/v1/admin/makerspace/{world['space'].pk}/payments"
    row = _ledger(world, number, paid=paid)
    prove(world, "POST", f"{base}/{row.pk}/{tail}", f"{base}/{NOBODY}/{tail}", body or {}, home=home, **extra)
    return row


def test_mark_offline_roles_and_tenancy():
    world = _world("rcm-mo", "billing.pay_links")
    row = _pay(world, "mark-offline", 1, body=settlement_payload())
    row.refresh_from_db()
    assert row.status == Payment.Status.PAID_OFFLINE


def test_waive_roles_and_tenancy():
    world = _world("rcm-wv")
    row = _pay(world, "waive", 1)
    row.refresh_from_db()
    assert row.status == Payment.Status.WAIVED


def test_amend_settlement_roles_and_tenancy():
    world = _world("rcm-am")
    _pay(world, "amend-settlement", 1, paid=True, body=settlement_payload(reference="rcm-amend"))


def test_offline_refund_roles_and_tenancy():
    world = _world("rcm-rf")
    refund = {"amount": "1.00", "reason": "rcm", "receipt": {
        "method": "cash", "reference": "", "refunded_at": timezone.now().isoformat()}}
    # the charge is a booking: no other area owns it, so a non-owner never learns it exists (404, not 403)
    _pay(world, "refund-offline", 1, paid=True, body=refund, families=GONE, payer=GONE)


def test_staff_pay_link_roles_and_tenancy():
    """The charge belongs to an account, so the home manager passes the gate and meets the typed 409."""
    world = _world("rcm-pl", "billing.pay_links")
    _pay(world, "pay-link", 1, home=409, payer=GONE)


def test_bulk_waive_roles_and_tenancy():
    world = _world("rcm-bw")
    space = world["space"]
    row = _ledger(world, 1)
    url = f"/api/v1/admin/makerspace/{space.pk}/payments/bulk/waive"
    writes = AuditLog.objects.count()
    seen = {slug: _codes(_send(p, "POST", url, {"ids": [row.pk]})) for slug, p in world["families"].items()}
    assert seen == {slug: DENIED for slug in FAMILIES}, seen
    assert _codes(_send(world["payer"], "POST", url, {"ids": [row.pk]})) == DENIED
    assert _codes(_send(None, "POST", url, {"ids": [row.pk]})) == ANON
    real = _send(world["foreign"], "POST", url, {"ids": [row.pk]})
    none = _send(world["foreign"], "POST", url, {"ids": [NOBODY]})
    assert _codes(real) == _codes(none) == GONE
    assert AuditLog.objects.count() == writes
    assert Payment.objects.get(pk=row.pk).status == Payment.Status.PENDING
    home = _send(world["manager"], "POST", url, {"ids": [row.pk]})
    assert home.status_code == 200, home.content
    assert Payment.objects.get(pk=row.pk).status == Payment.Status.WAIVED
    assert _send(world["manager"], "POST", url, {"ids": [NOBODY]}).status_code == 404


def test_deposit_release_roles_and_tenancy():
    """Inventory and handover hold return authority over a loan deposit (decision 242(c)); the other areas get 404."""
    from apps.hardware_requests.models import HardwareRequest
    from tests.payments.test_audit_0120_refunds_receipts_scope import _cash_payment

    world = _world("rcm-dr")
    space = world["space"]
    row = _cash_payment(space, world["manager"])
    HardwareRequest.objects.filter(pk=row.subject_id).update(status=HardwareRequest.Status.RETURNED)
    base = f"/api/v1/admin/makerspace/{space.pk}/payments"
    body = {"amount": "10.00", "reason": "Deposit released", "receipt": {
        "method": "cash", "reference": "slip", "refunded_at": timezone.now().isoformat()}}
    prove(world, "POST", f"{base}/{row.pk}/release-deposit", f"{base}/{NOBODY}/release-deposit", body,
          home=200, holders=("inventory_manager", "handover"), families=GONE, payer=GONE)


def test_paid_claim_confirm_and_reject_roles_and_tenancy():
    world = _world("rcm-pc", "billing.offline_claims")
    space = world["space"]
    for verb, number, home in (("confirm", 1, 200), ("reject", 2, 200)):
        row = _ledger(world, number)
        claim = PaymentClaim.objects.create(
            makerspace=space, payment=row, claimant=row.member, reference=f"UTR-RCM-{number}",
            paid_on=timezone.localdate(), method="upi", amount=row.amount)
        base = f"/api/v1/admin/makerspace/{space.pk}/paid-claims"
        prove(world, "POST", f"{base}/{claim.pk}/{verb}", f"{base}/{NOBODY}/{verb}", {}, home=home, payer=GONE)
        claim.refresh_from_db()
        assert claim.status == (PaymentClaim.Status.CONFIRMED if verb == "confirm" else PaymentClaim.Status.REJECTED)


def test_refund_case_decline_roles_and_tenancy():
    from apps.payments.services_refund_cases import request_refund

    world = _world("rcm-rc")
    space = world["space"]
    paid = _ledger(world, 1, paid=True)
    case = request_refund(paid, member=paid.member, reason="rcm")
    base = f"/api/v1/admin/makerspace/{space.pk}/refund-cases"
    prove(world, "POST", f"{base}/{case.pk}/decline", f"{base}/{NOBODY}/decline", {"note": "no"}, home=200, families=GONE, payer=GONE)
    assert RefundCase.objects.get(pk=case.pk).status == "declined"


def test_finance_entry_void_roles_and_tenancy():
    world = _world("rcm-fe", "finance.ledger")
    space = world["space"]
    created = _send(world["manager"], "POST", f"/api/v1/admin/makerspace/{space.pk}/finance/entries", {
        "kind": "expense", "domain": "general", "category": "rent", "method": "bank_transfer", "amount": "12.00",
        "currency": "inr", "entry_date": "2026-10-01", "description": "rcm"})
    assert created.status_code == 201, created.content
    base = f"/api/v1/admin/makerspace/{space.pk}/finance/entries"
    entry = created.json()["id"]
    # the area owners may void their own area's entries; the sweep's HOLDS table lists them for this ledger
    prove(world, "POST", f"{base}/{entry}/void", f"{base}/{NOBODY}/void", {"reason": "Wrong month"}, home=200,
          holders=("inventory_manager", "machine_manager", "event_manager"), payer=GONE)
    assert LedgerEntry.objects.get(pk=entry).voided_at is not None

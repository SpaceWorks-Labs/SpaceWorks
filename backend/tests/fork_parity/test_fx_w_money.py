"""Money sweep regressions through the ledger, staff APIs and scheduled recovery."""

from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.payments.models import ManualSettlement, Payment, PaymentDocument, Refund, RefundCase
from apps.shop.models import ShopOrder, ShopStockMovement
from tests.event_reimbursements.conftest import cmd, make_world, world  # noqa: F401
from tests.events.orders_helpers import events_rail  # noqa: F401  decision 2144: holds need a real rail
from tests.makerspaces.test_membership_renewal_automation import renewal_setup  # noqa: F401
from tests.payments.event_payouts.conftest import finance_bundle  # noqa: F401
from tests.return_helpers import authenticated_client, settlement_details
from tests.shop.helpers import client, line, member, payment_for, product, shop_manager, shop_space
from tests.shop.test_consumable_costs import _linked
from tests.shop.test_checkout_online import _order
from tests.shop.test_pos import _sale

pytestmark = pytest.mark.django_db


def asserted(response, status, code=None):
    assert (response.status_code, response.json().get("code")) == (status, code), response.content
    return response.json()


def placed(space, variant, *, quantity=1):
    response = asserted(_order(space, member(space), [line(variant, quantity)]), 201)
    return ShopOrder.objects.get(pk=response["order"]["id"])


@pytest.mark.parametrize("close", ["settle", "cancel", "lapse"])
def test_paid_shop_order_shortage_releases_hold_and_opens_one_case(close, monkeypatch):
    from apps.inventory.models import InventoryProduct
    from apps.shop.orders_core import order_payment
    from apps.shop.services_orders import cancel_unpaid, lapse
    from apps.shop.settlement import settle_paid_order
    from apps.shop.tasks import missed_settlements

    space = shop_space("fx-w-stock", "shop.online", "shop.holds", "shop.consumable_link", "inventory.consumables")
    seller = shop_manager(space)
    item, variant = _linked(space, seller, stock=2)
    order = placed(space, variant, quantity=2)
    stale = payment_for(order)
    # A shortage the shop could not prevent: an adjustment may no longer take held units (see
    # tests/shop/test_leads_01_stock_holds.py), so the count is changed underneath the hold.
    InventoryProduct.objects.filter(pk=item.pk).update(available_quantity=1)
    Payment.objects.filter(pk=stale.pk).update(status=Payment.Status.PAID_ONLINE)
    if close != "settle":
        monkeypatch.setattr("apps.shop.services_orders.order_payment", lambda row: stale, raising=False)
    if close == "cancel":
        cancel_unpaid(order, actor=seller)
    elif close == "lapse":
        ShopOrder.objects.filter(pk=order.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
        lapse(order.pk)
    else:
        settle_paid_order(order.pk)
    assert settle_paid_order(order.pk).status == ShopOrder.Status.UNFULFILLED
    assert order.pk not in missed_settlements(50)
    assert order.holds.get().released_at is not None
    payment = order_payment(order)
    assert list(payment.refund_cases.values_list("kind", "reason_code", "due_amount")) == [
        ("due", "shop_unfulfilled", payment.amount),
    ]


@pytest.mark.usefixtures("events_rail")
@pytest.mark.parametrize("close", ["cancel", "expire"])
def test_paid_ticket_order_checks_the_locked_charge_before_releasing_the_seat(close, monkeypatch):
    from apps.events.models import EventOrder
    from apps.events import orders_settlement
    from apps.events.orders_cancel import cancel_pending_order
    from apps.events.reminders_payments import expire
    from tests.events.orders_helpers import place, ticketed_event, verified

    _, event, _, ticket = ticketed_event()
    buyer = verified("fx-w-ticket")
    asserted(place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 1}]), 201)
    order = EventOrder.objects.get(event=event)
    original = orders_settlement.order_payment
    stale = original(order)
    Payment.objects.filter(pk=stale.pk).update(status=Payment.Status.PAID_ONLINE)
    monkeypatch.setattr(orders_settlement, "order_payment", lambda row, locked=False: (
        original(row, locked=True) if locked else stale
    ))
    (cancel_pending_order(order, actor=buyer) if close == "cancel" else expire(order.pk))
    order.refresh_from_db()
    assert (order.status, order.hold.release_reason) == ("paid", "paid")
    assert not stale.refund_cases.exists()


def test_exclusive_tax_returns_and_replays_reach_the_charge_total():
    from apps.payments.tax.models_tax import MakerspaceTaxSettings

    space = shop_space("fx-w-tax", "billing.tax", "shop.returns")
    seller = shop_manager(space)
    MakerspaceTaxSettings.objects.create(makerspace=space, mode="single", tax_name="VAT", rate_bps=500,
                                         prices_include_tax=False)
    _, variant = product(space, seller, price="6.25", stock=4)
    order = ShopOrder.objects.get(pk=asserted(_sale(space, seller, [line(variant, 2)]), 201)["id"])
    assert payment_for(order).amount == Decimal("13.13")
    url = reverse("admin-shop-order-returns", args=[order.pk])
    body = {"rows": [{"line_id": order.lines.get().pk, "quantity": 1, "disposition": "restock"}]}
    api = client(seller)
    for _ in range(2):
        asserted(api.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="first-return"), 200)
    assert order.returns.count() == 1
    asserted(api.post(url, {**body, "reason": "different"}, format="json", HTTP_IDEMPOTENCY_KEY="first-return"),
             409, "idempotency_conflict")
    asserted(api.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="last-return"), 200)
    assert list(order.returns.order_by("pk").values_list("amount", flat=True)) == [Decimal("6.56"), Decimal("6.57")]
    assert payment_for(order).refund_cases.get().due_amount == Decimal("13.13")
    audit = AuditLog.objects.filter(action="shop.refund_requested", target_id=str(order.pk)).latest("pk")
    assert audit.meta["currency"] == order.currency and Decimal(audit.meta["amount"]) == Decimal("6.57")


def test_shop_report_groups_sales_by_currency():
    from apps.payments.models import MakerspacePaymentSettings

    space = shop_space("fx-w-report")
    seller = shop_manager(space)
    _, variant = product(space, seller, price="10")
    for currency in ("usd", "inr"):
        MakerspacePaymentSettings.objects.update_or_create(makerspace=space, defaults={"default_currency": currency})
        asserted(_sale(space, seller, [line(variant)]), 201)
    result = asserted(client(seller).get(reverse("admin-shop-report", args=[space.pk])), 200)
    assert {group["currency"]: Decimal(group["totals"]["sales"]) for group in result["by_currency"]} == {
        "usd": Decimal("10"), "inr": Decimal("10"),
    }


@pytest.mark.parametrize("kind, quantity", [("restock", 2), ("count", -1)])
def test_stock_corrections_replay_before_applying_the_delta(kind, quantity):
    space = shop_space("fx-w-stock-key")
    seller = shop_manager(space)
    _, variant = product(space, seller, stock=3)
    url = reverse("admin-shop-variant-stock", args=[variant.pk])
    api = client(seller)
    body = {"kind": kind, "quantity": quantity, "reason": "Inventory check"}
    for _ in range(2):
        result = asserted(api.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="stock-count"), 200)
        assert result["on_hand"] == 3 + quantity
    asserted(api.post(url, {**body, "reason": "Edited"}, format="json", HTTP_IDEMPOTENCY_KEY="stock-count"),
             409, "idempotency_conflict")
    assert ShopStockMovement.objects.filter(variant=variant, reason="Inventory check").count() == 1


def test_desk_refuses_cash_when_online_order_no_longer_has_stock():
    from apps.inventory.availability import release_shop_hold
    from apps.shop.models import ShopCheckoutHold
    from apps.shop.services_catalogue import move_stock

    space = shop_space("fx-w-desk", "shop.online")
    seller = shop_manager(space)
    _, variant = product(space, seller, stock=1)
    order = placed(space, variant)
    assert release_shop_hold(order, ShopCheckoutHold.Reason.EXPIRED) == 1
    move_stock(variant, actor=seller, kind="count", quantity=-1, reason="No units present")
    response = client(seller).post(f"/api/v1/admin/shop/orders/{order.pk}/take-payment/", {"method": "cash"}, format="json")
    asserted(response, 409, "out_of_stock")
    payment = payment_for(order)
    assert payment.status == Payment.Status.PENDING
    assert not ManualSettlement.objects.filter(payment=payment).exists()
    assert not AuditLog.objects.filter(target_id=str(order.pk), action="shop.order_paid_at_desk").exists()


def test_sale_cost_retries_the_price_frozen_when_the_original_write_failed(monkeypatch):
    from apps.inventory.models import InventoryProduct
    from apps.machines.models_tracking import ConsumableCostRecord
    from apps.shop.consumable_costs import sweep_sale_costs

    space = shop_space("fx-w-shop-cost", "shop.consumable_link", "inventory.consumables")
    seller = shop_manager(space)
    item, variant = _linked(space, seller, unit_cost="2.50")
    with monkeypatch.context() as patch:
        patch.setattr("apps.machines.consumable_costs.record_cost", Mock(side_effect=RuntimeError("temporary error")))
        order = ShopOrder.objects.get(pk=asserted(_sale(space, seller, [line(variant, 2)]), 201)["id"])
    move = ShopStockMovement.objects.get(order=order, kind="sale")
    entry = AuditLog.objects.get(action="shop.sale_cost_failed", target_id=str(move.pk))
    assert Decimal(entry.meta["price"]["unit_cost"]) == Decimal("2.50")
    InventoryProduct.objects.filter(pk=item.pk).update(unit_cost=Decimal("9.00"))
    future = timezone.now() + timedelta(minutes=16)
    monkeypatch.setattr(timezone, "now", lambda: future)
    sweep_sale_costs(limit=10)
    sweep_sale_costs(limit=10)
    assert list(ConsumableCostRecord.objects.filter(source_kind="shop_sale", source_id=move.pk)
                .values_list("cost_total_minor", "currency")) == [(500, "INR")]


def test_cash_refund_key_replays_receipt_before_the_remaining_balance_check():
    from apps.payments.documents import issue_receipt
    from tests.payments.test_offline_refunds import cash_deposit, payload, url
    from tests.shop.helpers import switch

    space, staff, payment = cash_deposit("fx-w-refund")
    switch(space, "billing.documents")
    payment.makerspace = space
    issue_receipt(payment)
    api, body = authenticated_client(staff), payload("6.00", reference="cash slip")
    for _ in range(2):
        asserted(api.post(url(payment), body, format="json", HTTP_IDEMPOTENCY_KEY="cash-retry"), 200)
    asserted(api.post(url(payment), {**body, "amount": "5.00"}, format="json", HTTP_IDEMPOTENCY_KEY="cash-retry"),
             409, "idempotency_key_reused")
    refund = Refund.objects.get(payment=payment)
    assert PaymentDocument.objects.filter(refund=refund, kind="credit_note").count() == 1
    audit = AuditLog.objects.get(action="payment.refund_recorded", target_id=str(payment.pk))
    assert (Decimal(audit.meta["amount"]), audit.meta["currency"]) == (refund.amount, payment.currency)


@pytest.mark.parametrize("flag_enabled,captured_minor,held", [
    (False, 10000, False), (True, 10000, True), (False, 9500, True), (True, 9500, True),
])
def test_cancelled_charge_capture_is_a_refund_case_with_or_without_receipt_hold(flag_enabled, captured_minor, held):
    from apps.payments.capture_flags import receipt_held
    from tests.l5_local.test_capture_flags import _online, _paid, switch

    space, _, payment = _online("fx-w-capture")
    switch(space, "billing.capture_flags", on=flag_enabled)
    Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.CANCELED)
    for event_id in ("evt_first", "evt_replay"):
        assert _paid(space, space.slug, event_id, captured_minor).status == Payment.Status.PAID_ONLINE
    assert _paid(space, space.slug, "evt_replay", captured_minor) is None
    case = payment.refund_cases.get()
    assert (case.status, case.kind, case.due_amount, case.separate_capture) == (
        "open", "due", Decimal(captured_minor).scaleb(-2), True)
    assert case.capture_flags.get().provider_payment_id == f"pi_{space.slug}"
    assert receipt_held(payment) is held
    assert not payment.refunds.exists()


def test_cancelled_capture_in_another_currency_is_visible_but_cannot_spend_the_charge_balance():
    from apps.payments.capture_flags import receipt_held
    from tests.l5_local.test_capture_flags import _online, _paid, switch
    from tests.payments.test_refund_case_decisions import approve

    space, staff, payment = _online("fx-w-capture-currency")
    switch(space, "billing.capture_flags", on=False)
    Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.CANCELED)
    _paid(space, space.slug, "evt_foreign_currency", 1250, currency="usd")
    case = payment.refund_cases.get()
    assert case.due_amount == Decimal("12.50") and case.policy_snapshot["capture_currency"] == "usd"
    assert receipt_held(payment)
    assert not PaymentDocument.objects.filter(payment=payment, kind="receipt").exists()
    asserted(approve(staff, case, {}), 409, "refund_capture_unavailable")
    case.refresh_from_db()
    assert case.status == "open" and not payment.refunds.exists()


def test_two_captures_for_the_same_cancelled_charge_each_get_one_due_case():
    from apps.payments.services_webhooks import apply_webhook_event
    from tests.l5_local.test_capture_flags import _online, switch

    space, _, payment = _online("fx-w-two-captures")
    switch(space, "billing.capture_flags", on=False)
    Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.CANCELED)
    for event, intent, amount in [("evt_1", "pi_one", 10000), ("evt_2", "pi_two", 5000), ("evt_3", "pi_two", 5000)]:
        apply_webhook_event(space, {"id": event, "type": "checkout.session.completed", "data": {"object": {
            "id": f"cs_{space.slug}", "payment_status": "paid", "payment_intent": intent,
            "amount_total": amount, "currency": "inr",
        }}})
    assert set(payment.refund_cases.values_list("kind", "capture_flags__provider_payment_id", "due_amount")) == {
        ("due", "pi_one", Decimal("100")), ("due", "pi_two", Decimal("50")),
    }


@pytest.mark.parametrize("problem", ["expired", "restricted"])
def test_paid_admission_ineligible_to_activate_gets_one_full_refund_case(problem):
    from apps.makerspaces.membership_admission_payments import resume_after_payment, sweep_admissions
    from apps.makerspaces.membership_admission_settings import update_settings
    from apps.makerspaces.membership_services import request_membership
    from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipRequest
    from tests.makerspaces.test_membership_admission_api import person, setup_space

    space, staff = setup_space("fx-w-join")
    applicant = person("fx-w-applicant")
    plan = MembershipPlan.objects.create(makerspace=space, name="Paid", interval="monthly", amount=10)
    update_settings(staff, space, {"join_mode": "open", "payment_timing": "before_activation", "default_plan": plan})
    admission = MembershipRequest.objects.get(pk=request_membership(applicant, space)["request_id"])
    payment = admission.admission_payment
    assert admission.state == "awaiting_payment"
    Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.PAID_ONLINE)
    if problem == "expired":
        sweep_admissions(now=admission.expires_at + timedelta(seconds=1))
    else:
        applicant.access_status = "restricted"
        applicant.save(update_fields=["access_status"])
        resume_after_payment(payment.pk)
    resume_after_payment(payment.pk)
    admission.refresh_from_db()
    assert admission.state == ("expired" if problem == "expired" else "canceled")
    assert list(payment.refund_cases.values_list("status", "due_amount")) == [("open", payment.amount)]
    assert not MakerspaceMembership.objects.filter(makerspace=space, user=applicant).exists()


def test_donation_cancel_conflict_commits_the_paid_gift_and_case():
    from apps.payments.donations.services import create_gift
    from tests.payments.test_audit_0120_seams_events_shop_membership_donations import _donor, _gift_space
    from tests.return_helpers import make_member

    space = _gift_space("fx-w-gift")
    staff = make_member("fx-w-gift-staff", space)
    gift, payment = create_gift(space, _donor(space, "fx-w-donor"), amount=Decimal("50"))
    Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.PAID_ONLINE)
    cancel_url = reverse("admin-donation-cancel", args=[space.pk, gift.pk])
    asserted(authenticated_client(staff).post(cancel_url, {"reason": "Cancel this gift"}, format="json"),
             409, "donation_already_paid")
    gift.refresh_from_db()
    assert gift.status == "paid"
    assert list(payment.refund_cases.values_list("kind", "due_amount")) == [("due", Decimal("50"))]


def test_donation_settlement_audits_failure_and_the_sweep_recovers_once(monkeypatch):
    from apps.payments.donations.services import create_gift
    from apps.payments.donations.settlement import resume_settlement
    from apps.payments.donations.tasks import sweep_paid_donations
    from tests.payments.test_audit_0120_seams_events_shop_membership_donations import _donor, _gift_space

    space = _gift_space("fx-w-gift-recovery")
    gift, payment = create_gift(space, _donor(space, "fx-w-gift-recovery-donor"), amount=Decimal("50"))
    Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.PAID_ONLINE)
    payment.refresh_from_db()
    with monkeypatch.context() as patch:
        patch.setattr("apps.payments.donations.tax_receipts.freeze", Mock(side_effect=RuntimeError("temporary failure")))
        assert resume_settlement(payment) is None
    assert AuditLog.objects.filter(action="donation.settlement_failed", target_id=str(payment.pk)).exists()
    gift.refresh_from_db()
    assert gift.status == "pending"
    future = timezone.now() + timedelta(minutes=16)
    monkeypatch.setattr(timezone, "now", lambda: future)
    sweep_paid_donations(space)
    sweep_paid_donations(space)
    gift.refresh_from_db()
    assert gift.status == "paid"
    assert AuditLog.objects.filter(action="donation.paid", target_id=str(gift.pk)).count() == 1


def test_failed_deposit_and_late_fee_are_audited_and_recovered(monkeypatch):
    from apps.hardware_requests.loan_charges_issue import on_request_issued
    from apps.hardware_requests.loan_charges_return import on_request_closed
    from apps.hardware_requests.models import HardwareRequest
    from apps.hardware_requests.tasks_loans import sweep_missing_loan_charges
    from tests.hardware_requests.test_loan_payments import loan_space
    from tests.return_helpers import make_issued_request, make_product

    space, staff = loan_space("fx-w-loan", loan_deposit_mode="fixed", loan_deposit_amount=Decimal("5"),
                             loan_late_fee_per_day=Decimal("3"))
    now = timezone.now()
    opened, closed = [make_issued_request(space, staff, [(make_product(space, name=name), 1)])
                      for name in ("Issued", "Returned")]
    HardwareRequest.objects.filter(pk__in=[opened.pk, closed.pk]).update(
        issued_at=now - timedelta(days=4), return_due_at=now - timedelta(days=2),
    )
    HardwareRequest.objects.filter(pk=closed.pk).update(status="returned", closed_at=now)
    with monkeypatch.context() as patch:
        patch.setattr("apps.hardware_requests.loan_charges_issue.deposit_quote", Mock(side_effect=RuntimeError("pricing")))
        patch.setattr("apps.hardware_requests.loan_charges_return.raise_late_fee", Mock(side_effect=RuntimeError("pricing")))
        on_request_issued(opened.pk, staff)
        on_request_closed(closed.pk, staff)
    for row, stage, subject in ((opened, "issue", "loan_deposit"), (closed, "return", "loan_late_fee")):
        assert AuditLog.objects.filter(action="loan.charge_failed", target_id=str(row.pk),
                                       meta__stage=stage, meta__subject_type=subject).count() == 1
    sweep_missing_loan_charges(now=now + timedelta(minutes=16))
    sweep_missing_loan_charges(now=now + timedelta(minutes=16))
    for row, subject, action in ((opened, "loan_deposit", "loan.deposit_raised"),
                                 (closed, "loan_late_fee", "loan.late_fee_raised")):
        payment = Payment.objects.get(makerspace=space, subject_id=row.pk, subject_type=subject)
        audit = AuditLog.objects.get(action=action, target_id=str(row.pk))
        assert (Decimal(audit.meta["amount"]), audit.meta["currency"]) == (payment.amount, payment.currency)


def test_failed_checkout_rental_is_recovered_once(monkeypatch):
    from apps.hardware_requests.loan_charges_issue import raise_rental_at_checkout
    from apps.hardware_requests.models import HardwareRequest
    from apps.hardware_requests.tasks_loans import sweep_missing_loan_charges
    from tests.hardware_requests.test_loan_rental import space_with_rental
    from tests.return_helpers import make_issued_request, make_product

    space, staff = space_with_rental("fx-w-rental")
    now = timezone.now()
    loan = make_issued_request(space, staff, [(make_product(space), 1)])
    HardwareRequest.objects.filter(pk=loan.pk).update(issued_at=now, return_due_at=now + timedelta(days=2))
    with monkeypatch.context() as patch:
        patch.setattr("apps.hardware_requests.loan_charges_rental.raise_rental", Mock(side_effect=RuntimeError("retry")))
        assert raise_rental_at_checkout(loan.pk, staff) is None
    assert AuditLog.objects.filter(action="loan.charge_failed", target_id=str(loan.pk),
                                   meta__stage="issue", meta__subject_type="loan_rental").exists()
    for _ in range(2):
        sweep_missing_loan_charges(now=now + timedelta(minutes=16))
    payment = Payment.objects.get(makerspace=space, subject_id=loan.pk, subject_type="loan_rental")
    assert payment.amount == Decimal("5.00")


def test_renewal_failure_backoff_lets_the_next_term_out_of_the_bounded_queue(renewal_setup, monkeypatch):
    from apps.makerspaces import membership_renewals as renewals
    from apps.makerspaces.membership_plan_services import create_term
    from tests.makerspaces.test_membership_plans import member as new_member

    space, staff, _, plan, first = renewal_setup
    second = create_term(staff, new_member("fx-w-renew-next", space), plan, starts_at=first.starts_at + timedelta(days=1))
    process = renewals._process

    def fail_first(term_id, now, counts):
        if term_id == first.pk:
            raise RuntimeError("One renewal failed")
        return process(term_id, now, counts)

    monkeypatch.setattr(renewals, "_process", fail_first)
    now = first.ends_at - timedelta(days=3)
    assert renewals.run_membership_renewals(now=now, limit=1)["failed"] == 1
    assert renewals.run_membership_renewals(now=now, limit=1)["charged"] == 1
    second.refresh_from_db()
    assert second.renewal_payment_id is not None


def test_renewal_discovery_filters_module_off_before_the_bounded_slice(renewal_setup):
    from apps.makerspaces.membership_renewals import run_membership_renewals
    from apps.makerspaces.models import MembershipPlan, MembershipTerm
    from tests.makerspaces.test_membership_plans import member as new_member
    from tests.module_helpers import disable_module
    from tests.return_helpers import make_space

    _, _, _, _, live = renewal_setup
    closed_space = make_space("fx-w-renew-disabled")
    disabled_plan = MembershipPlan.objects.create(makerspace=closed_space, name="Disabled", amount=10, interval="monthly")
    other = MembershipTerm.objects.create(membership=new_member("fx-w-renew-closed", closed_space), plan=disabled_plan,
                                           starts_at=live.starts_at - timedelta(days=1), ends_at=live.ends_at - timedelta(days=1))
    disable_module(closed_space, "membership")
    assert run_membership_renewals(now=live.ends_at - timedelta(days=3), limit=1)["charged"] == 1
    live.refresh_from_db()
    other.refresh_from_db()
    assert live.renewal_payment_id is not None and other.renewal_payment_id is None


def test_expired_term_intentionally_keeps_renewal_debt_and_a_late_payment_opens_one_term(renewal_setup):
    from apps.makerspaces.membership_renewals import grace_end, run_membership_renewals
    from apps.makerspaces.models import MembershipTerm
    from apps.payments.reconciliation import mark_offline

    _, staff, _, _, term = renewal_setup
    run_membership_renewals(now=term.ends_at - timedelta(days=3))
    term.refresh_from_db()
    payment = term.renewal_payment
    later = grace_end(term) + timedelta(days=3)
    run_membership_renewals(now=later)
    term.refresh_from_db()
    payment.refresh_from_db()
    assert term.status == "expired" and payment.status == "pending"
    mark_offline(payment, staff, settlement_details())
    run_membership_renewals(now=later)
    run_membership_renewals(now=later)
    successor = MembershipTerm.objects.get(renewed_from=term)
    assert successor.starts_at == term.ends_at and successor.status == "active"


@pytest.mark.parametrize("settled", [False, True])
def test_unpaid_pass_releases_its_cap_after_the_pay_window_but_paid_pass_keeps_it(settled):
    from apps.makerspaces.guest_pass_day import sell_day_pass
    from apps.makerspaces.guest_pass_lifecycle import DAY_PASS_PAY_WINDOW
    from apps.makerspaces.guest_pass_policy import GuestPassError
    from apps.makerspaces.local_time import to_local
    from tests.makerspaces.test_guest_passes import _product, _space
    from tests.makerspaces.test_membership_j1 import user

    space = _space("fx-w-pass", charges=True)
    buyer, other = user("fx-w-pass-first"), user("fx-w-pass-other")
    product_row = _product(space, daily_cap=1)
    now = timezone.now()
    day = to_local(space, now).date() + timedelta(days=1)
    first, payment = sell_day_pass(buyer, space, buyer, product_row, day=day)
    after = payment.created_at + DAY_PASS_PAY_WINDOW + timedelta(seconds=1)
    if settled:
        Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.PAID_ONLINE)
        with pytest.raises(GuestPassError) as refusal:
            sell_day_pass(other, space, other, product_row, day=day, now=after)
        assert (refusal.value.status_code, refusal.value.detail["code"]) == (400, "day_pass_sold_out")
    else:
        second, _ = sell_day_pass(other, space, other, product_row, day=day, now=after)
        assert second.pk != first.pk
    first.refresh_from_db()
    payment.refresh_from_db()
    assert (first.status, payment.status) == (("issued", "paid_online") if settled else ("expired", "canceled"))


@pytest.mark.parametrize("fully_covered", [False, True])
def test_cancelled_renewal_restores_the_exact_applied_credit_once(fully_covered):
    from apps.makerspaces.membership_plan_services import cancel_term, create_term
    from apps.makerspaces.membership_renewal_charges import raise_renewal
    from apps.makerspaces.models import VolunteerCredit
    from apps.payments.reconciliation import cancel_pending
    from tests.money_modes.test_volunteer_credit import _world

    space, staff, user, plan, membership = _world()
    value = plan.renewal_price if fully_covered else Decimal("5.00")
    credit = VolunteerCredit.objects.create(makerspace=space, member=user, kind="discount", currency=plan.currency,
                                            minutes_converted=60, amount=value)
    term = create_term(staff, membership, plan)
    assert raise_renewal(term) == "charged"
    term.refresh_from_db()
    assert bool(term.renewal_covered_at) == fully_covered
    cancel_term(staff, term)
    cancel_pending(makerspace=space, subject_type="membership_term", subject_id=term.pk, actor=staff)
    credit.refresh_from_db()
    assert credit.status == "used"
    assert list(VolunteerCredit.objects.filter(split_from=credit, status="available").values_list("amount", flat=True)) == [value]
    assert AuditLog.objects.filter(action="membership.volunteer_credit_restored", target_id=str(credit.pk)).count() == 1


def test_legacy_credit_only_cancellation_audits_the_missing_renewal_link():
    from apps.makerspaces.membership_plan_services import cancel_term, create_term
    from apps.makerspaces.models import VolunteerCredit
    from apps.makerspaces.volunteer_credit import reduce_charge, stamp_applied
    from tests.money_modes.test_volunteer_credit import _world

    space, staff, user, plan, membership = _world()
    credit = VolunteerCredit.objects.create(
        makerspace=space, member=user, kind="discount", currency=plan.currency,
        minutes_converted=60, amount=plan.renewal_price,
    )
    term = create_term(staff, membership, plan)
    remaining, used = reduce_charge(space, user, plan.renewal_price, plan.currency, term_days=30)
    assert remaining == 0
    stamp_applied(staff, space, used, None)
    covered_at = timezone.now()
    term.renewal_covered_at = covered_at
    term.save(update_fields=["renewal_covered_at"])

    cancel_term(staff, term)

    term.refresh_from_db()
    assert (term.status, term.renewal_covered_at) == ("cancelled", covered_at)
    assert term.renewal_credit_review_at is not None
    assert not VolunteerCredit.objects.filter(split_from=credit, status="available").exists()
    assert AuditLog.objects.filter(
        makerspace=space, actor=staff, action="membership.renewal_credit_review_opened", target_id=str(term.pk),
    ).count() == 1


def test_price_drop_does_not_compare_a_prepaid_renewal_in_the_previous_currency(renewal_setup, monkeypatch):
    from apps.makerspaces.membership_renewal_charges import raise_renewal
    from apps.payments.price_drop.find_membership import find_membership

    _, _, _, plan, running = renewal_setup
    now = running.ends_at - timedelta(days=2)
    monkeypatch.setattr(timezone, "now", lambda: now)
    assert raise_renewal(running) == "charged"
    running.refresh_from_db()
    Payment.objects.filter(pk=running.renewal_payment_id).update(status=Payment.Status.PAID_ONLINE)
    plan.currency, plan.amount, plan.renewal_amount = "inr", Decimal("1"), Decimal("1")
    assert find_membership(plan) == []


def test_membership_refund_retries_an_approved_term_cancellation(monkeypatch, django_capture_on_commit_callbacks):
    from apps.payments.refund_membership_term import retry_term_ends
    from apps.payments.services_refund_partial import add_due_share
    from tests.payments.refund_case_helpers import receipt_payload
    from tests.payments.test_refund_case_decisions import approve
    from tests.payments.test_refund_membership_policy import setup
    from tests.return_helpers import make_member

    space, _, covered, payment, _ = setup("fx-w-term-cancel")
    staff = make_member("fx-w-term-cancel-staff", space)
    assert payment.status == Payment.Status.PAID_OFFLINE
    case = add_due_share(payment, amount=payment.amount, reason_code="membership_cancelled", actor=staff)
    with monkeypatch.context() as patch:
        patch.setattr("apps.makerspaces.membership_plan_services.cancel_term", Mock(side_effect=RuntimeError("temporary")))
        with django_capture_on_commit_callbacks(execute=True):
            asserted(approve(staff, case, {"receipt": receipt_payload()}), 200)
    covered.refresh_from_db()
    assert covered.status == "active"
    assert AuditLog.objects.filter(action="payment.refund_case_term_end_failed", meta__case_id=case.pk).exists()
    assert AuditLog.objects.filter(action="payment.refund_case_term_end_queued", target_id=str(case.pk)).exists()
    future = timezone.now() + timedelta(minutes=16)
    monkeypatch.setattr(timezone, "now", lambda: future)
    retry_term_ends(space, limit=10)
    retry_term_ends(space, limit=10)
    covered.refresh_from_db()
    assert covered.status == "cancelled"
    assert AuditLog.objects.filter(action="membership.term_cancelled", target_id=str(covered.pk)).count() == 1


def test_archived_shop_variant_does_not_create_a_new_reorder_draft():
    from apps.procurement.models import ToBuyItem
    from apps.shop.reorder import stock_fell
    from apps.shop.services_catalogue import archive_variant, save_product

    space = shop_space("fx-w-reorder", "shop.reorder", "inventory.tobuy")
    seller = shop_manager(space)
    variant = save_product(space, {"name": "Archived item", "variants": [{"price": 10, "reorder_point": 3}]},
                           actor=seller).variants.get()
    archive_variant(variant, actor=seller)
    assert stock_fell(variant.pk) is None
    assert not ToBuyItem.objects.filter(source_shop_variant=variant).exists()


def test_shop_purge_voids_pending_shop_charges_and_keeps_receipts_in_scope():
    from apps.accounts.models import User
    from apps.makerspaces.module_purge import purge_module
    from tests.shop.helpers import module_off

    space, other = [shop_space(f"fx-w-purge-{index}", "shop.online") for index in (1, 2)]
    seller, other_seller = shop_manager(space), shop_manager(other)
    _, variant = product(space, seller)
    _, other_variant = product(other, other_seller)
    pending = payment_for(placed(space, variant))
    foreign = payment_for(placed(other, other_variant))
    sold = ShopOrder.objects.get(pk=asserted(_sale(space, seller, [line(variant)]), 201)["id"])
    settled = payment_for(sold)
    assert settled.status == Payment.Status.PAID_OFFLINE
    root = User.objects.create_superuser(username="fx-w-purge-root", email="fx-w-root@example.test", password="test-password")
    module_off(space)
    assert purge_module(space, "shop", actor=root)["shop_charges_voided"] == 1
    pending.refresh_from_db()
    foreign.refresh_from_db()
    settled.refresh_from_db()
    assert (pending.status, foreign.status, settled.status) == ("canceled", "pending", "paid_offline")
    assert AuditLog.objects.filter(makerspace=space, action="payment.canceled", target_id=str(pending.pk), actor=root).count() == 1


def test_shop_price_and_bundle_audits_capture_their_before_and_after_values():
    from apps.shop.services_catalogue import save_product

    space = shop_space("fx-w-kit-audit", "shop.bundles")
    seller = shop_manager(space)
    _, part = product(space, seller)
    kit = save_product(space, {"name": "Kit", "kind": "kit", "bundle_mode": True,
                               "variants": [{"price": 20}], "components": [{"variant_id": part.pk, "quantity": 2}]},
                       actor=seller)
    variant = kit.variants.get()
    save_product(space, {"variants": [{"id": variant.pk, "price": 25}],
                         "components": [{"variant_id": part.pk, "quantity": 3}]}, actor=seller, product=kit)
    changed = AuditLog.objects.get(makerspace=space, action="shop.variant_updated", target_id=str(variant.pk))
    assert (Decimal(changed.meta["previous_price"]), Decimal(changed.meta["price"]), changed.meta["currency"]) == (
        Decimal(20), Decimal(25), "usd",
    )
    changed = AuditLog.objects.get(makerspace=space, action="shop.product_updated", target_id=str(kit.pk))
    assert changed.meta["components_before"] == [{"component_id": part.pk, "quantity": 2}]
    assert changed.meta["components_after"] == [{"component_id": part.pk, "quantity": 3}]


def test_procurement_currencies_wide_cost_and_protection_after_recording():
    from apps.payments.models_ledger_entries import LedgerEntry
    from apps.procurement.models import ToBuyItem
    from apps.procurement.reports import build_procurement_performance
    from tests.procurement.test_mark_bought import space_with, url
    from tests.return_helpers import make_member

    space = space_with("fx-w-procurement")
    seller = make_member("fx-w-purchaser", space)
    api = authenticated_client(seller)
    for currency, cost in [("usd", "10"), ("inr", "150000000")]:
        item = ToBuyItem.objects.create(makerspace=space, kind="hardware", name=currency)
        result = asserted(api.post(url(item), {"amount": cost, "currency": currency, "method": "cash"}, format="json"), 200)
        assert (result["purchase_recorded"], result["actual_currency"], Decimal(result["actual_unit_cost"])) == (
            True, currency, Decimal(cost),
        )
        target = reverse("procurement:to-buy-detail", args=[item.pk])
        asserted(api.patch(target, {"status": "cancelled"}, format="json"), 409, "purchase_recorded")
        asserted(api.patch(target, {"actual_unit_cost": "1.00"}, format="json"), 409, "purchase_recorded")
        asserted(api.delete(target), 409, "purchase_recorded")
        assert AuditLog.objects.filter(action="procurement.bought", target_id=str(item.pk), meta__currency=currency,
                                       meta__quantity=1, meta__previous_status="requested", meta__status="received").exists()
    assert LedgerEntry.objects.filter(makerspace=space, source_kind="procurement.to_buy").count() == 2
    report = build_procurement_performance(space.pk)
    assert {row["actual_currency"]: row["actual_total"] for row in report.records} == {
        "usd": Decimal("10"), "inr": Decimal("150000000"),
    }


def test_procurement_receipt_deletion_refuses_received_purchase_before_storage(monkeypatch):
    from apps.procurement.models import ToBuyItem, ToBuyReceipt
    from tests.procurement.test_mark_bought import space_with
    from tests.return_helpers import make_member

    space = space_with("fx-w-receipt-lock")
    seller = make_member("fx-w-receipt-staff", space)
    item = ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Gloves", status="received")
    receipt = ToBuyReceipt.objects.create(to_buy_item=item, object_key=f"procurement/{space.pk}/receipt.pdf", uploaded_by=seller)
    delete = Mock()
    monkeypatch.setattr("apps.procurement.storage.delete_object", delete)
    asserted(authenticated_client(seller).delete(reverse("procurement:to-buy-receipt-detail", args=[receipt.pk])),
             409, "purchase_receipt_locked")
    delete.assert_not_called()
    assert ToBuyReceipt.objects.filter(pk=receipt.pk).exists()


def test_procurement_create_has_replay_identity_and_quantity_bounds():
    from apps.procurement.models import ToBuyItem
    from tests.procurement.test_mark_bought import space_with
    from tests.return_helpers import make_member

    space = space_with("fx-w-buy-retry")
    api = authenticated_client(make_member("fx-w-buy-staff", space))
    url = reverse("procurement:to-buy-list", args=[space.pk]) + "?kind=hardware"
    body = {"name": "Consumable", "quantity": 5, "estimated_unit_cost": "6"}
    first = asserted(api.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="add"), 201)
    replay = asserted(api.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="add"), 201)
    assert replay["id"] == first["id"] and ToBuyItem.objects.filter(makerspace=space).count() == 1
    asserted(api.post(url, {**body, "quantity": 10}, format="json", HTTP_IDEMPOTENCY_KEY="add"),
             409, "idempotency_conflict")
    detail = reverse("procurement:to-buy-detail", args=[first["id"]])
    for response in (api.post(url, {**body, "quantity": 2**31}, format="json"),
                     api.patch(detail, {"quantity": 2**31}, format="json")):
        assert response.status_code == 400
        assert response.data["quantity"][0].code == "max_value"


def test_procurement_receipt_presign_normalizes_alias_before_signing(monkeypatch):
    from apps.procurement.models import ToBuyItem
    from tests.procurement.test_mark_bought import space_with
    from tests.return_helpers import make_member

    space = space_with("fx-w-mime")
    staff = make_member("fx-w-mime-staff", space)
    item = ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Tools")
    sign = Mock(return_value={"method": "PUT", "url": "https://storage.example.test"})
    monkeypatch.setattr("apps.procurement.storage.presigned_upload", sign)
    response = authenticated_client(staff).post(reverse("procurement:to-buy-receipt-presign", args=[item.pk]),
                                              {"filename": "receipt.jfif", "content_type": "image/pjpeg", "size": 5},
                                              format="json")
    payload = asserted(response, 201)
    assert payload["object_key"].endswith(".jfif")
    sign.assert_called_once_with(payload["object_key"], "image/jpeg", exact_bytes=5)


def test_procurement_pdf_prefix_and_download_filename_preserve_attachment_type(monkeypatch):
    from io import BytesIO
    from apps.procurement import storage
    from tests.event_reimbursements.test_http_receipt_journey import pdf_receipt

    raw = b"\n\n" + pdf_receipt()
    key = "procurement/1/a-receipt.pdf"
    s3 = Mock()
    s3.head_object.return_value = {"ContentLength": len(raw)}
    s3.get_object.return_value = {"Body": BytesIO(raw)}
    monkeypatch.setattr(storage, "_client", lambda: s3)
    monkeypatch.setattr(storage, "_public_client", lambda: s3)
    assert storage.validate_receipt_object(key).content_type == "application/pdf"
    storage.presigned_get_url(key)
    assert s3.generate_presigned_url.call_args.kwargs["Params"]["ResponseContentDisposition"] == (
        'attachment; filename="procurement-receipt.pdf"'
    )


def test_large_unit_tracked_procurement_purchase_records_spend_without_bulk_creating_units():
    from apps.inventory.models import InventoryAsset
    from apps.payments.models_ledger_entries import LedgerEntry
    from apps.procurement.models import ToBuyItem
    from tests.procurement.test_mark_bought import space_with, url
    from tests.return_helpers import make_member, make_product

    space = space_with("fx-w-tracked-cap")
    staff = make_member("fx-w-tracked-staff", space)
    origin = make_product(space, tracking_mode="individual", available_quantity=0, total_quantity=0)
    item = ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Large order", quantity=501,
                                   source_product=origin)
    asserted(authenticated_client(staff).post(url(item), {"amount": "20", "method": "cash"}, format="json"), 200)
    assert not InventoryAsset.objects.filter(product=origin).exists()
    assert LedgerEntry.objects.filter(makerspace=space, source_kind="procurement.to_buy", source_id=str(item.pk)).exists()
    assert AuditLog.objects.filter(action="procurement.restock_skipped", target_id=str(item.pk),
                                   meta__reason="conversion_unit_limit").exists()


def test_archived_procurement_origin_can_be_paid_but_cannot_be_moved_or_restocked():
    from apps.payments.models_ledger_entries import LedgerEntry
    from apps.procurement.models import ToBuyItem
    from apps.shop.services_catalogue import archive_variant
    from tests.return_helpers import make_member

    space = shop_space("fx-w-retired-origin", "inventory.tobuy")
    staff = make_member("fx-w-origin-purchaser", space)
    _, variant = product(space, staff, stock=2)
    archive_variant(variant, actor=staff)
    item = ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Kit parts", source_shop_variant=variant,
                                   quantity=10, status="received")
    api = authenticated_client(staff)
    response = api.post(reverse("procurement:to-buy-move-to-inventory", args=[item.pk]),
                        {"mode": "create", "quantity": 10, "name": "Refill"}, format="json")
    asserted(response, 400, "procurement_origin_move_forbidden")
    ToBuyItem.objects.filter(pk=item.pk).update(status="requested")
    saved = asserted(api.post(reverse("procurement:to-buy-mark-bought", args=[item.pk]),
                              {"amount": "15", "method": "cash"}, format="json"), 200)
    assert saved["source_shop_variant"] == variant.pk and saved["purchase_recorded"] is True
    variant.refresh_from_db()
    assert variant.on_hand == 2
    assert LedgerEntry.objects.filter(makerspace=space, source_id=str(item.pk), source_kind="procurement.to_buy").count() == 1
    assert AuditLog.objects.filter(action="procurement.restock_skipped", target_id=str(item.pk),
                                   meta__reason="shop_origin_unavailable").exists()


def test_procurement_sweep_seeds_a_missed_draft_when_capability_returns():
    from apps.procurement.auto_drafts import draft_for_product, sweep_auto_drafts
    from apps.procurement.models import ToBuyItem
    from tests.return_helpers import make_product, make_space
    from tests.shop.helpers import switch

    space = make_space("fx-w-auto-draft")
    switch(space, "inventory.tobuy", on=False)
    inventory = make_product(space, name="Low glue", is_consumable=True, reorder_point=3,
                             available_quantity=1, total_quantity=1)
    assert draft_for_product(inventory.pk) is None
    switch(space, "inventory.tobuy")
    sweep_auto_drafts(space, limit=10)
    sweep_auto_drafts(space, limit=10)
    assert ToBuyItem.objects.filter(source_product=inventory).count() == 1


@pytest.mark.parametrize("purpose, filename, declared, expected", [
    ("reimbursement_receipt", "phone.heif", "image/heif", "image/heic"),
    ("reimbursement_receipt", "phone.jpg", "image/jpg", "image/jpeg"),
    ("reimbursement_payee_document", "bank.pdf", "", "application/pdf"),
    ("reimbursement_payee_document", "scan.jpeg", "image/pjpeg", "image/jpeg"),
])
def test_finance_upload_policy_canonicalizes_before_the_signed_storage_request(purpose, filename, declared, expected):
    from apps.payments.event_payouts.attachment_policy import validate_upload
    from apps.payments.event_payouts.errors import PayoutError

    data = {"question_id": "receipt", "filename": filename, "bytes": 12, "mime": declared}
    assert validate_upload(data, purpose=purpose) == expected
    with pytest.raises(PayoutError) as invalid:
        validate_upload({**data, "mime": "image/gif"}, purpose=purpose)
    assert (invalid.value.status_code, invalid.value.detail["code"]) == (400, "file_type_unsupported")


@pytest.mark.django_db(transaction=True)
def test_extensionless_finance_download_uses_the_verified_mime(finance_bundle):
    from apps.payments.event_payouts.downloads import response
    from tests.payments.event_payouts.conftest import request_for

    b = finance_bundle
    type(b.asset).objects.filter(pk=b.asset.pk).update(original_filename="receipt")
    request = request_for(b.actor, cmd())
    request.method = "HEAD"
    download = response(request=request, makerspace_id=b.space.pk, asset_id=b.asset.pk, storage=Mock())
    assert download.status_code == 200
    assert download["Content-Disposition"] == "attachment; filename=finance-document.pdf; filename*=UTF-8''receipt.pdf"


@pytest.mark.django_db(transaction=True)
def test_lapsed_appeal_restores_original_decision_and_releases_only_its_reservation(world, monkeypatch):
    from apps.event_reimbursements import claim_workflow
    from apps.event_reimbursements.tasks import sweep_deadlines_task
    from tests.event_reimbursements.helpers import decision_data, submitted

    claim, _, line_id = submitted(world, monkeypatch)
    claim_workflow.decide(request=world.finance, event_id=world.event.pk, claim_id=claim.pk,
                          data=decision_data(world, claim, line_id, 6000, outcome="partially_approved"))
    claim.refresh_from_db()
    original = claim.current_decision_id
    claim_workflow.appeal(event_id=world.event.pk, actor=world.owner, request=world.member_session,
                         data=cmd(claim.version, current_revision=claim.current_revision_id, statement="More evidence"))
    deadline = timezone.now() + timedelta(days=2)
    data = decision_data(world, claim, line_id, 0, outcome="returned_for_info")
    data.update(line_decisions=[], info_due_at=deadline)
    claim_workflow.decide(request=world.finance, event_id=world.event.pk, claim_id=claim.pk, data=data)
    monkeypatch.setattr(timezone, "now", lambda: deadline)
    sweep_deadlines_task()
    sweep_deadlines_task()
    claim.refresh_from_db()
    world.pool.refresh_from_db()
    assert (claim.state, claim.current_decision_id, claim.appeal.resolved_decision_id) == ("partially_approved", original, original)
    assert (world.pool.reserved_minor, world.pool.committed_minor) == (0, 6000)
    assert world.pool.entries.filter(kind="release", amount_minor=-4000).count() == 1


@pytest.mark.django_db(transaction=True)
def test_authorized_finance_extend_during_pause_and_resume_shift_deadlines_once(world, monkeypatch):
    from rest_framework.test import APIClient

    from apps.accounts import reauthentication
    from apps.event_reimbursements import programme_workflow
    from apps.event_reimbursements.models import ReimbursementClaim, ReimbursementWorkItem
    from apps.event_reimbursements.tasks import sweep_deadlines_task
    from tests.accounts.test_reauthentication import PASSWORD, request as session_request
    from tests.event_reimbursements.helpers import accepted
    from tests.event_reimbursements.test_http_receipt_journey import send

    award = accepted(world)
    paused = world.event.ends_at + timedelta(minutes=1)
    monkeypatch.setattr(timezone, "now", lambda: paused)
    sweep_deadlines_task()
    claim = ReimbursementClaim.objects.get(award=award)

    def finance_session():
        request = session_request(world.manager)
        assert reauthentication.verify(request, password=PASSWORD)["verified"]
        return request

    def configure(enabled, request):
        world.programme.refresh_from_db()
        world.pool.refresh_from_db()
        return programme_workflow.configure(request=request, event_id=world.event.pk, data=cmd(
            world.programme.version, policy_revision=world.programme.finance_policy_revision,
            settings={"enabled": enabled}, pool_id=world.pool.pk, expected_pool_version=world.pool.version,
            budget_delta_minor=0, reason_code="approved",
        ))

    pause_session = finance_session()
    configure(False, pause_session)
    api = APIClient()
    api.force_authenticate(world.manager, token=pause_session.auth)
    due = claim.effective_due_at + timedelta(days=1)
    target = {"pk": world.event.pk, "claim_id": claim.pk}
    command = cmd(claim.version, due_revision=claim.due_revision, due_at=due,
                  reason_code="deadline_extension", note="Organizer pause")
    space = world.event.makerspace
    modules = space.enabled_modules
    space.enabled_modules = [key for key in modules if key not in {"events", "event_reimbursements"}]
    space.save(update_fields=["enabled_modules"])
    before = ReimbursementClaim.objects.values().get(pk=claim.pk)
    work_before = list(ReimbursementWorkItem.objects.filter(claim=claim).order_by("pk").values())
    audits = AuditLog.objects.count()
    refused = asserted(send(api, "post", "admin-event-reimbursement-claim-extend", target, command),
                       404, "module_disabled")
    assert refused["module"] == "events"
    assert ReimbursementClaim.objects.values().get(pk=claim.pk) == before
    assert list(ReimbursementWorkItem.objects.filter(claim=claim).order_by("pk").values()) == work_before
    assert AuditLog.objects.count() == audits
    space.enabled_modules = modules
    space.save(update_fields=["enabled_modules"])
    asserted(send(api, "post", "admin-event-reimbursement-claim-extend", target, command), 200)
    pause_duration = timedelta(days=2, microseconds=123456)
    resumed = paused + pause_duration
    monkeypatch.setattr(timezone, "now", lambda: resumed)
    resume_session = finance_session()
    configure(True, resume_session)
    configure(True, resume_session)
    claim.refresh_from_db()
    assert claim.state == "open" and claim.effective_due_at == due + pause_duration
    assert ReimbursementWorkItem.objects.get(claim=claim, state="pending").due_at == claim.effective_due_at
    assert list(AuditLog.objects.filter(makerspace=space, action__in=(
        "event.reimbursement.claim_clock_resumed", "event.reimbursement.claim_deadline_resumed",
    )).order_by("action").values_list("action", "meta__paused_seconds")) == [
        ("event.reimbursement.claim_clock_resumed", "172800.123456"),
        ("event.reimbursement.claim_deadline_resumed", "172800.123456"),
    ]


@pytest.mark.django_db(transaction=True)
def test_failed_deadline_work_gets_terminal_audit_and_is_not_rediscovered(world, monkeypatch):
    from apps.event_reimbursements import tasks
    from apps.event_reimbursements.models import ReimbursementWorkItem
    from tests.event_reimbursements.helpers import accepted

    award = accepted(world)
    work = ReimbursementWorkItem.objects.get(award=award, kind="claim_open", state="pending")
    work.attempts = 5
    work.save(update_fields=["attempts"])
    due = work.due_at + timedelta(seconds=1)
    ReimbursementWorkItem.objects.filter(event=world.event, state="pending").exclude(pk=work.pk).update(
        due_at=due + timedelta(days=1))
    monkeypatch.setattr(timezone, "now", lambda: due)
    broken = Mock(side_effect=RuntimeError("permanent fault"))
    monkeypatch.setattr(tasks, "sweep_one", broken)
    tasks.sweep_deadlines_task()
    tasks.sweep_deadlines_task()
    work.refresh_from_db()
    assert (work.state, work.attempts) == ("failed", 6)
    assert AuditLog.objects.filter(action="event.reimbursement.deadline_failed", target_id=str(work.pk),
                                   meta__event_id=world.event.pk).exists()
    broken.assert_called_once_with(event_id=world.event.pk, award_id=award.pk, work_id=work.pk)


def test_grafana_money_queries_group_each_currency_and_platform_space():
    from apps.analytics.catalogue.registry import installed_views, VIEWS_VERSION
    from apps.analytics.db_names import PLATFORM_SCHEMA, SPACE_SCHEMA
    from apps.analytics.grafana_dashboards import dashboard

    def sqls(area, schema):
        return [panel["targets"][0]["rawSql"] for panel in dashboard(
            area, uid="inspect", datasource={}, schema=schema, label="SpaceWorks",
        )["panels"]]

    for sql in sqls("money", SPACE_SCHEMA):
        assert "currency" in sql.split("GROUP BY")[1]
    for sql in sqls("money", PLATFORM_SCHEMA):
        assert "makerspace_id" in sql.split("GROUP BY")[1] and "AS space" in sql
    membership = sqls("membership", SPACE_SCHEMA)[0]
    assert "track = 'community'" in membership and "status = 'active'" in membership
    catalogue = {view.name: {column.name for column in view.columns} for view in installed_views()}
    assert "currency" in catalogue["refund_cases"]
    assert {"estimated_currency", "actual_currency"} <= catalogue["to_buy_items"]
    assert VIEWS_VERSION >= 4


def test_analytics_connection_lists_failed_views_without_sql_and_clears_on_recovery(monkeypatch):
    from apps.analytics import db_ddl, db_sync
    from tests.analytics_l25.helpers import manager, space as analytics_space, space_url

    space = analytics_space("fx-w-views")
    staff = manager(space)
    create_view = db_ddl.create_view

    def fail_payment(cursor, schema, name, *args):
        if name == "payments":
            raise RuntimeError("private database error")
        return create_view(cursor, schema, name, *args)

    with monkeypatch.context() as patch:
        patch.setattr(db_ddl, "create_view", fail_payment)
        assert db_sync.sync(force=True).state == "synced"
    api = authenticated_client(staff)
    url = space_url("-connection", space)
    assert asserted(api.get(url), 200)["views_failed"] == ["payments"]
    assert db_sync.sync().failed == {}
    assert asserted(api.get(url), 200)["views_failed"] == []


def test_analytics_sync_retries_an_orphan_drop_without_touching_the_live_connection(
    monkeypatch, django_capture_on_commit_callbacks,
):
    from apps.analytics import db_sync, provisioning
    from apps.analytics.models import AnalyticsConnection
    from tests.analytics_l25.helpers import space as analytics_space

    retired, active = analytics_space("fx-w-drop"), analytics_space("fx-w-live")
    orphan = provisioning.generate_login_name(retired.pk)
    live = provisioning.generate_login_name(active.pk)
    for spot, role in ((retired, orphan), (active, live)):
        row = AnalyticsConnection.objects.create(makerspace=spot, login_role=role)
        provisioning.ensure_login(role, provisioning.new_password(), spot.pk)
    with monkeypatch.context() as patch:
        patch.setattr(provisioning, "drop_login", Mock(side_effect=provisioning.ProvisioningFailed))
        with django_capture_on_commit_callbacks(execute=True):
            AnalyticsConnection.objects.filter(makerspace=retired).delete()
    assert provisioning.login_exists(orphan)
    assert AuditLog.objects.filter(makerspace=retired, action="analytics.login_drop_failed", meta__role=orphan).exists()
    db_sync.sync()
    assert not provisioning.login_exists(orphan) and provisioning.login_exists(live)
    assert AuditLog.objects.filter(action="analytics.orphan_login_revoked", meta__role=orphan).count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("owner_initiated", [True, False])
def test_payee_erasure_audit_preserves_the_owner_and_retention_distinction(finance_bundle, monkeypatch, owner_initiated):
    from apps.payments.event_payouts import obligation_workflow, payee_workflow
    from apps.payments.event_payouts.retention import purge_payees
    from tests.payments.event_payouts.conftest import request_for
    from tests.payments.event_payouts.test_cancel_unpaid import cancel_data, detach
    from tests.payments.event_payouts.test_ledger import ready_payee

    b = finance_bundle
    payee = ready_payee(b)
    detach(b)
    data = cancel_data(b.obligation)
    obligation_workflow.cancel_unpaid(request=request_for(b.actor, data), obligation_id=b.obligation.pk, data=data)
    payee.refresh_from_db()
    now = payee.purge_due_at + timedelta(seconds=1)
    monkeypatch.setattr(timezone, "now", lambda: now)
    b.obligation.refresh_from_db()
    if owner_initiated:
        data = cmd(b.obligation.version)
        payee_workflow.delete(request=request_for(b.owner, data), obligation_id=b.obligation.pk, data=data)
    else:
        assert purge_payees(b.obligation.pk, now=now) == 1
    payee.refresh_from_db()
    mark = AuditLog.objects.get(action="finance.event_payout.payee_purged", target_id=str(payee.pk))
    assert payee.state == "purged"
    assert (mark.actor_id, mark.meta["trigger"]) == ((b.owner.pk, "owner") if owner_initiated else (None, "retention"))


@pytest.mark.django_db(transaction=True)
def test_partial_payout_closes_only_the_unpaid_commitment(world, monkeypatch):
    from types import SimpleNamespace
    from uuid import uuid4

    from django.db import transaction
    from apps.event_reimbursements import claim_workflow
    from apps.payments.event_payouts import payout_workflow
    from apps.payments.event_payouts.eligibility_workflow import hold_for_domain_review_locked
    from apps.payments.event_payouts.obligation_models import EventPayoutObligation
    from apps.payments.event_payouts.queries import paid
    from rest_framework.test import APIClient
    from tests.event_reimbursements.helpers import decision_data, submitted
    from tests.event_reimbursements.test_http_receipt_journey import send
    from tests.payments.event_payouts.conftest import request_for
    from tests.payments.event_payouts.test_ledger import ready_payee, record_data

    claim, _, line_id = submitted(world, monkeypatch)
    claim_workflow.decide(request=world.finance, event_id=world.event.pk, claim_id=claim.pk,
                          data=decision_data(world, claim, line_id, 10000))
    obligation = EventPayoutObligation.objects.get(source_uuid=claim.uuid)
    payee = ready_payee(SimpleNamespace(obligation=obligation, owner=world.owner, actor=world.manager))
    data = record_data(obligation, payee, 4000)
    payout_workflow.record(request=request_for(world.manager, data), obligation_id=obligation.pk, data=data)
    obligation.refresh_from_db()
    world.pool.refresh_from_db()
    assert world.pool.committed_minor == 10000
    data = cmd(obligation.version, expected_revision_sequence=obligation.current_revision.sequence,
               expected_pool_version=world.pool.version, reason_code="no_liability", note="Close the unpaid remainder")
    api = APIClient()
    request = request_for(world.manager, data)
    api.force_authenticate(world.manager, token=request.auth)
    args = {"makerspace_id": world.space.pk, "obligation_id": obligation.pk}
    assert "close_remainder" in asserted(api.get(reverse("finance-event-payout-detail", kwargs=args)), 200)["allowed_actions"]
    for _ in range(2):
        response = asserted(send(api, "post", "finance-event-payout-cancel", args, data), 200)
        assert response["state"] == "settled"
    obligation.refresh_from_db()
    world.pool.refresh_from_db()
    assert (obligation.approved_minor, paid(obligation), world.pool.committed_minor) == (4000, 4000, 4000)
    assert world.pool.entries.filter(kind="adjust_commitment", amount_minor=-6000).count() == 1

    with transaction.atomic():
        obligation = EventPayoutObligation.objects.select_for_update().get(pk=obligation.pk)
        hold_count = obligation.hold_history.count()
        result = hold_for_domain_review_locked(
            obligation, actor=world.manager, operation_id=uuid4(), reason_code="claim_appeal",
        )
    assert result is None
    assert obligation.hold_history.count() == hold_count


@pytest.mark.django_db(transaction=True)
def test_finance_income_expense_and_payout_stay_with_the_event_after_deletion(finance_bundle):
    from django.db import transaction
    from apps.events.services_core import lock_event_parent
    from apps.events.models import EventRegistration
    from apps.payments import ledger_api
    from apps.payments.event_payouts import eligibility_workflow, payout_workflow
    from apps.payments.models_event_budget import EventFinanceBudget
    from apps.payments.reports_finance_ledger import event_finance
    from tests.payments.event_payouts.conftest import request_for
    from tests.payments.event_payouts.test_ledger import ready_payee, record_data
    from tests.payments.refund_case_helpers import charge

    b = finance_bundle
    registration = EventRegistration.objects.create(event=b.event, member=b.owner, status="registered")
    payment = charge(b.space, b.owner, subject_id=registration.pk, provider="stripe", currency="inr",
                     status=Payment.Status.PAID_ONLINE, amount="2000")
    event_id = b.event.pk
    EventFinanceBudget.objects.create(makerspace=b.space, event=b.event, event_id_snapshot=event_id,
                                      currency="inr", amount=4000, set_by=b.actor)
    ledger_api.record_expense(b.space, "events", None, Decimal("500"), "inr", "cash", "", None, "manual", "",
                              b.actor, category="events", event=b.event)
    payee = ready_payee(b)
    data = record_data(b.obligation, payee, b.obligation.approved_minor)
    payout_workflow.record(request=request_for(b.actor, data), obligation_id=b.obligation.pk, data=data)
    b.obligation.refresh_from_db()
    assert b.obligation.state == "settled"
    assert eligibility_workflow.hold_for_domain_review_locked(
        b.obligation, actor=b.actor, operation_id=cmd()["operation_id"], reason_code="event_cancelled",
    ) is None
    assert not b.obligation.hold_history.exists()
    with transaction.atomic():
        lock_event_parent(b.event, strength="update").get()  # deleting a draft holds the event before its rows
        b.event.delete()
    assert payment.event_id_snapshot == event_id
    [row] = event_finance(b.space, event_id=event_id)
    assert (row["income"], row["expenses"], row["payouts"], row["budget_left"]) == (
        Decimal("2000"), Decimal("500"), Decimal("1500"), Decimal("2000"),
    )

"""Scoped pricing, refunds, dashboard counters, payment queues and report export."""
from decimal import Decimal
from io import BytesIO
from uuid import uuid4


RATE_GET = ("pricing-default", "GET")
RATE_PUT = ("pricing-default", "PUT")
IMPACT = ("pricing-impact", "POST")
DISCOUNTS = ("pricing-discounts", "GET")
OVERRIDE_GET = ("pricing-override", "GET")
OVERRIDE_PUT = ("pricing-override", "PUT")
REFUND_PUT = ("refund-policy-detail", "PUT")
REFUND_DELETE = ("refund-policy-detail", "DELETE")
QUEUE = ("payment-area-queue", "GET")
SUMMARY = ("payment-area-queue-summary", "GET")
ATTENTION = ("operations-attention", "GET")
REPORT = ("report-export", "GET")
CASES = {RATE_GET, RATE_PUT, IMPACT, DISCOUNTS, OVERRIDE_GET, OVERRIDE_PUT,
         REFUND_PUT, REFUND_DELETE, QUEUE, SUMMARY, ATTENTION, REPORT}
COMPONENT = "rental_per_loan"


def pending_membership(world):
    # 1290 sweep: raise a fresh, real account's pending term charge through the ledger writer; backend/apps/payments/services.py:39-105 and area_queue.py:85-103
    from apps.payments.models import Payment
    from apps.payments.services import create_payment
    from tests.rbac_f6_helpers import community_member

    membership = community_member(world.space, f"d07-queue-{uuid4().hex[:10]}")
    return create_payment(makerspace=world.space, subject_type=Payment.SubjectType.MAKERSPACE_MEMBERSHIP,
                          subject_id=membership.pk, member=membership.user, amount=Decimal("17"),
                          currency="usd", created_by=world.actor, subject_label="D07 membership dues")


def pricing_control(case, world):
    from tests.return_helpers import make_product

    # 1290 sweep: choose the real loans rate card and its inventory-item target; backend/apps/payments/views_pricing.py:38-94 and views_pricing_items.py:69-111
    rates = {"mode": "paid", "lines": [{"component": COMPONENT, "amount": "4.00"}]}
    if case in {RATE_GET, RATE_PUT}:
        return {"domain": "loans"}, rates if case == RATE_PUT else None, None, None
    product = make_product(world.space, name="D07 priced clamp")
    if case == IMPACT:
        return {"domain": "loans"}, rates, None, product
    binding = {"target_type": "inventory_product", "target_id": product.pk}
    return binding, {"component": COMPONENT, "mode": "free"} if case == OVERRIDE_PUT else None, None, product


def control(case, world, store):
    if case in {RATE_GET, RATE_PUT, IMPACT, OVERRIDE_GET, OVERRIDE_PUT}:
        return pricing_control(case, world)
    if case == DISCOUNTS:
        # 1290 sweep: persist a current all-member pricing rule through the normal writer; backend/apps/payments/views_pricing_discounts.py:53-60 and pricing/discount_services.py:85-97
        from apps.payments.pricing.discount_services import create_discount

        row = create_discount(world.actor, world.space, {
            "name": "D07 member discount", "audience": "all_members", "percent_bps": 1000, "domains": ["loans"]})
        return {}, None, None, row
    if case in {REFUND_DELETE, REFUND_PUT}:
        # 1290 sweep: target the events default and seed the policy that DELETE requires; backend/apps/payments/views_refund_policies.py:50-75,98-116
        from apps.payments.models import RefundPolicy

        bindings = {"area": RefundPolicy.Area.EVENTS}
        if case == REFUND_DELETE:
            RefundPolicy.objects.update_or_create(makerspace=world.space, area=bindings["area"], plan=None,
                                                   defaults={"updated_by": world.actor, "full_before_minutes": 60})
        body = {"full_before_minutes": 60, "partial_before_minutes": 30, "partial_percent": 25}
        return bindings, body if case == REFUND_PUT else None, None, None
    if case == REPORT:
        # 1290 sweep: use the reviewed taken-items report and issue a real loan for its XLSX row; backend/apps/operations/views_reports.py:242-246, reports_inventory.py:78-90 and report_download.py:27-59
        from tests.census.adapters.d07_sweep_batch18_loans import request_control

        _, _, request = request_control(("active-loans", "GET"), world, store)
        return {"report_key": "taken-items"}, None, {"format": "xlsx"}, request.items.get().product
    payment = pending_membership(world)
    query = {"member": payment.member_id} if case == QUEUE else {"area": "money"} if case == ATTENTION else None
    return {}, None, query, payment


def filtered_rows(case, actions):
    # 1290 sweep: the seeded membership debt is visible only to the membership charge owner or all-area finance; backend/apps/payments/area_queue.py:53-77,85-103 and reconciliation_authority.py:16-20
    if {"manage_makerspace", "view_finance"} & actions:
        return None
    if case == QUEUE:
        return {"count": 0, "next": None, "previous": None, "results": []}
    if case == SUMMARY:
        return {"groups": []}
    return None


def assert_control(case, response, witness, actions):
    # 1290 sweep: verify the exact price component, configured policy, exported item or own-area projection; backend/apps/payments/views_pricing_items.py:47-66, backend/apps/payments/views_area_queue.py:103-122 and backend/apps/operations/dashboard_attention.py:196-208,226-251
    if case == REPORT:
        from openpyxl import load_workbook

        workbook = load_workbook(BytesIO(response.content), read_only=True)
        try:
            rows = list(workbook["Report"].values)
            assert rows[0] == ("product", "issued_quantity")
            assert (witness.name, 1) in rows[1:]
        finally:
            workbook.close()
        return
    data = getattr(response, "data", None)
    if case in {RATE_GET, RATE_PUT}:
        assert data["domain"] == "loans"
        if case == RATE_PUT:
            assert data["stored"] and data["mode"] == "paid"
            assert Decimal(next(line["amount"] for line in data["lines"] if line["component"] == COMPONENT)) == 4
    elif case == IMPACT:
        assert data["domain"] == "loans" and data["changed"] >= 1
        assert any(change["target_id"] == witness.pk and change["component"] == COMPONENT
                   and Decimal(change["after"]) == 4 for change in data["changes"])
    elif case == DISCOUNTS:
        assert witness.pk in {row["id"] for row in data}
    elif case in {OVERRIDE_GET, OVERRIDE_PUT}:
        assert (data["target_type"], data["target_id"], data["domain"]) == ("inventory_product", witness.pk, "loans")
        line = next(row for row in data["components"] if row["component"] == COMPONENT)
        if case == OVERRIDE_PUT:
            assert line["mode"] == "free" and Decimal(line["effective_amount"]) == 0
    elif case == REFUND_PUT:
        assert data["configured"] is True
        assert (data["area"], data["full_before_minutes"], data["partial_before_minutes"], data["partial_percent"]) == (
            "events", 60, 30, 25)
    elif case == QUEUE:
        assert data["count"] == 1
        assert [(row["id"], row["area"], row["status"]) for row in data["results"]] == [
            (witness.pk, "membership", "pending")]
    elif case == SUMMARY:
        group = next(row for row in data["groups"] if row["area"] == "membership")
        assert group["pending"] >= 1 and Decimal(group["owed"][witness.currency]) >= witness.amount
    elif case == ATTENTION:
        assert data["errors"] == []
        wanted = {"manage_makerspace", "view_finance"} & actions
        assert any(item["key"] == "payments_pending" and item["count"] >= 1 for item in data["waiting"]) == bool(wanted)

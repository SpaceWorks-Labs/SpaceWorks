"""Guest-pass charge expiry and offline receipt clock boundaries."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def day_pass(case, patch, suffix):
    from apps.makerspaces.guest_pass_day import sell_day_pass
    from tests.makerspaces.test_guest_passes import _product, _space
    from tests.makerspaces.test_membership_j1 import user

    end = case.bounds[1]
    space = _space(f"d04-{case.name}-{suffix}", charges=True)
    buyer = user(f"d04-{case.name}-{suffix}")
    freeze(patch, end - timedelta(minutes=30))
    row, payment = sell_day_pass(buyer, space, buyer, _product(space), day=case.date + timedelta(days=1))
    assert payment.created_at == end - timedelta(minutes=30)
    assert row.valid_until > end
    return space, row, payment


def pass_due(invoke, case, patch):
    space, _, payment = day_pass(case, patch, "due")
    other, _, _ = day_pass(case, patch, "foreign")
    assert other.pk != space.pk
    end = case.bounds[1]
    for at, due in ((end - EDGE, []), (end, [payment.pk]), (end + EDGE, [payment.pk])):
        assert list(invoke(at, makerspace_id=space.pk).values_list("pk", flat=True)) == due


def void_pass(invoke, case, patch):
    from django.db import transaction

    space, row, payment = day_pass(case, patch, "void")
    end = case.bounds[1]
    for at, due, status in ((end - EDGE, False, "pending"), (end, True, "canceled"), (end + EDGE, False, "canceled")):
        with transaction.atomic():
            assert invoke(row, at) is due
        payment.refresh_from_db()
        assert (payment.status, payment.makerspace_id, payment.subject_id) == (status, space.pk, row.pk)


def offline_refund(invoke, case, patch):
    from apps.audit.models import AuditLog
    from apps.payments.models import Refund
    from tests.payments.test_offline_refunds import cash_deposit

    end = case.bounds[1]
    for index, at in enumerate((end - EDGE, end, end + EDGE)):
        space, actor, payment = cash_deposit(f"d04-{case.name}-cash-{index}")
        freeze(patch, at)
        receipt = {"method": "cash", "refunded_at": (at - timedelta(hours=1)).isoformat(), "reference": ""}
        values = dict(amount="4.00", reason="Cash returned", receipt=receipt, actor=actor, idempotency_key="proof")
        refund = invoke(payment, **values)
        stored = Refund.objects.get(pk=refund.pk)
        assert (stored.settled_at, stored.refunded_at, stored.status, stored.amount) == (
            at, at - timedelta(hours=1), "succeeded", Decimal("4.00"))
        freeze(patch, at + timedelta(minutes=10))
        assert invoke(payment, **values).pk == refund.pk
        assert Refund.objects.filter(payment=payment).count() == 1
        entry = AuditLog.objects.get(makerspace=space, action="payment.refund_recorded", target_id=str(payment.pk))
        assert entry.meta["refund_id"] == refund.pk


def tax_inclusive(invoke, case, patch):
    for tax, total, amount, expected in (("5", "25", "25", True), ("5", "25", "30", False),
                                          ("0", "25", "25", False)):
        org = NS(tax_total=Decimal(tax), total=Decimal(total), amount_due=Decimal(amount))
        assert invoke(object(), org) is expected


CASES = {
    key(module, operation): callable_case(key(module, operation), exercise)
    for module, operation, exercise in (
        ("makerspaces.guest_pass_lifecycle", "day_pass_pay_window_due", pass_due),
        ("makerspaces.guest_pass_lifecycle", "_void_unpaid_day_charge", void_pass),
        ("payments.services_refunds_offline", "record_offline_refund", offline_refund),
        ("shop.serializers_public", "ShopBuyerOrderSerializer.get_tax_inclusive", tax_inclusive),
    )
}
DATABASE_CASES = {key("payments.services_refunds_offline", "record_offline_refund")}
TRANSACTIONAL_CASES = {key("makerspaces.guest_pass_lifecycle", name) for name in ("day_pass_pay_window_due", "_void_unpaid_day_charge")}

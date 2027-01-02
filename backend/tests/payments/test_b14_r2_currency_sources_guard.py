"""B14 r2 F3 without a database: a money field with no currency of its own is named in the
currency-change warning, or reviewed here with the reason it need not be."""
from django.apps import apps

from apps.payments.currency_change import SOURCES
from apps.payments.money_model import MoneyDecimalField

_RECORD = "a record of something already priced or paid; nothing new is charged from it"
_LINE = "a line of an order, which carries the currency"
REVIEWED = {
    "events.EventOrderLine.unit_amount": _LINE,
    "events.EventOrderLine.discount_amount": _LINE,
    "events.EventOrderLine.line_total": _LINE,
    "events.EventOrderDue.amount": "money owed back on an order, which carries the currency",
    "events.HackathonPrizeShare.amount": "a split of a listed prize, and the prize is counted",
    "shop.ShopOrderLine.unit_amount": _LINE,
    "shop.ShopOrderLine.discount_amount": _LINE,
    "shop.ShopOrderLine.line_total": _LINE,
    "shop.ShopOrderLine.taxable_amount": _LINE,
    "shop.ShopOrderLine.tax_amount": _LINE,
    "shop.ShopOrderReturn.amount": "money owed back on an order, which carries the currency",
    "payments.RefundCase.due_amount": "owed back on a Payment, which carries the currency",
    "payments.RefundCase.approved_amount": "owed back on a Payment, which carries the currency",
    "payments.PaymentDisputeEvent.amount": "belongs to a dispute, which carries the currency",
    "machines.MachineUsageEntry.price": _RECORD,
    "machines.MachineServiceRequest.payment_amount": _RECORD,
    "machines.ServiceRequestConsumableUsage.unit_price": _RECORD,
    "maintenance.SubjectMaintenanceLog.cost": _RECORD,
}


def _listed():
    named = set()
    for _kind, label, _lookup, query in SOURCES:
        pending = [query]
        while pending:
            for child in pending.pop().children:
                if isinstance(child, tuple):
                    named.add(f"{label}.{child[0].split('__')[0]}")
                else:
                    pending.append(child)
    return named


def _without_a_currency():
    for model in apps.get_models():
        if any(field.name.endswith("currency") for field in model._meta.concrete_fields):
            continue
        for field in model._meta.concrete_fields:
            if isinstance(field, MoneyDecimalField):
                yield f"{model._meta.label}.{field.name}"


def test_every_price_without_a_currency_is_listed_or_reviewed():
    missing = sorted(set(_without_a_currency()) - _listed() - set(REVIEWED))
    assert not missing, f"Add to currency_change.SOURCES, or review here: {missing}"


def test_the_reviewed_list_names_only_fields_that_still_exist():
    stale = sorted(set(REVIEWED) - set(_without_a_currency()))
    assert not stale, stale

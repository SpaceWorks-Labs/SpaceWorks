"""Order settlement verifies frozen ledger gross, including exclusive tax."""
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.models import EventCheckoutHold, EventPassType
from apps.events.orders_checkout import place_order
from apps.events.orders_settlement import settle_paid_order
from apps.events.passes import place_pass_order
from apps.events.reminders_payments import missed_settlements, sweep_order_checkouts_task
from apps.events.services_preflight import _matches_order_amount
from apps.payments.models import ManualSettlement, Refund, RefundCase
from apps.payments.tax.models_tax import MakerspaceTaxSettings
from tests.events.checkin_helpers import register
from tests.events.orders_helpers import l6_space, make_staff, settle_offline, ticketed_event, verified
from tests.events.test_series_passes import _series
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_events, pytest.mark.usefixtures("events_rail")]


@pytest.mark.parametrize("kind", ["pass", "tickets"])
@pytest.mark.parametrize("inclusive", [True, False])
@pytest.mark.parametrize("consumer", ["post_commit", "recovery"])
@pytest.mark.parametrize("full", [False, True], ids=["seated", "refund-due"])
@pytest.mark.parametrize("change", ["rate", "disabled"])
def test_taxed_order_settles_against_frozen_ledger_once(
        kind, inclusive, consumer, full, change, django_capture_on_commit_callbacks):
    space = l6_space("frozen-tax-r21")
    space.enabled_features += ["billing.tax"]
    space.save(update_fields=["enabled_features"])
    policy = MakerspaceTaxSettings.objects.create(makerspace=space, mode="single", tax_name="VAT",
        rate_bps=1800, prices_include_tax=inclusive)
    buyer = verified("frozen-tax-buyer")
    if kind == "pass":
        staff = make_staff(space)
        target = _series(space, staff)
        product = EventPassType.objects.create(makerspace=space, series=target, name="Season", amount=30)
        order, payment = place_pass_order(target, member=buyer, actor=buyer, pass_type_id=product.pk)
    else:
        _, target, staff, ticket = ticketed_event(space, amount=30)
        order, payment = place_order(target, member=buyer, actor=buyer,
            request={"tickets": [{"ticket_type_id": ticket.pk, "quantity": 1}]})
    gross = Decimal("30.00" if inclusive else "35.40")
    tax = "4.58" if inclusive else "5.40"
    expected_snapshot = {"version": 1, "mode": "single", "rate_bps": 1800, "inclusive": inclusive,
        "currency": payment.currency, "tax_name": "VAT", "supply_type": "single", "entered_amount": "30.00",
        "figures": {"gross": str(gross), "taxable": "25.42" if inclusive else "30.00", "tax": tax,
            "components": [{"code": "tax", "label": "VAT", "rate_bps": 1800, "amount": tax}]}}
    assert (order.total, payment.amount, payment.status) == (Decimal("30.00"), gross, "pending")
    assert payment.tax_snapshot == expected_snapshot
    frozen = deepcopy(payment.tax_snapshot)
    identity = (payment.pk, payment.member_id, payment.subject_type, payment.subject_id, payment.currency)
    seats = list(order.seats.order_by("pk").values_list("pk", "event_id"))
    assert len(seats) == (3 if kind == "pass" else 1)
    hold = EventCheckoutHold.objects.get(order=order)
    if full:
        hold.expires_at = timezone.now() - timedelta(minutes=1)
        hold.save(update_fields=["expires_at"])
        occupant = verified("tax-seat-occupant")
        for seat in order.seats.select_related("event"):
            seat.event.capacity = 1
            seat.event.save(update_fields=["capacity"])
            register(seat.event, occupant)
    if change == "rate":
        policy.rate_bps, policy.prices_include_tax = 5000, not inclusive
        policy.save()
    else:
        space.enabled_features.remove("billing.tax")
        space.save(update_fields=["enabled_features"])
    with django_capture_on_commit_callbacks(execute=consumer == "post_commit") as callbacks:
        settle_offline(payment, staff)
    assert callbacks
    receipt = ManualSettlement.objects.get(payment=payment)
    assert (receipt.method, receipt.amount, receipt.currency, receipt.recorded_by_id) == (
        "cash", gross, payment.currency, staff.pk)
    receipt_row = ManualSettlement.objects.filter(pk=receipt.pk).values().get()
    if consumer == "recovery":
        order.refresh_from_db()
        assert order.status == "pending"
        assert missed_settlements(50) == [order.pk]
        assert sweep_order_checkouts_task() == 1
    order.refresh_from_db()
    payment.refresh_from_db()
    hold.refresh_from_db()
    assert (payment.pk, payment.member_id, payment.subject_type, payment.subject_id, payment.currency) == identity
    assert (order.total, payment.amount, payment.status) == (Decimal("30.00"), gross, "paid_offline")
    assert payment.tax_snapshot == frozen == expected_snapshot
    assert ManualSettlement.objects.filter(pk=receipt.pk).values().get() == receipt_row
    assert ManualSettlement.objects.filter(payment=payment).count() == 1
    assert hold.released_at is not None and hold.release_reason == "paid"
    assert list(order.seats.order_by("pk").values_list("pk", "event_id")) == seats
    assert Refund.objects.filter(payment=payment).count() == 0
    if full:
        assert (order.status, order.paid_at) == ("unfulfilled", None)
        assert list(order.seats.order_by("pk").values_list("status", "registration_id")) == [("void", None)] * len(seats)
        case = RefundCase.objects.get(payment=payment)
        assert (case.status, case.due_amount) == ("open", gross)
        due = order.dues.get()
        assert (due.kind, due.amount, due.refund_case_id) == ("unfulfilled", gross, case.pk)
    else:
        assert order.status == "paid" and order.paid_at is not None
        assert list(order.seats.order_by("pk").values_list("status", "registration__member_id")) == [
            ("claimed", buyer.pk)] * len(seats)
        assert buyer.event_registrations.count() == len(seats)
        assert RefundCase.objects.filter(payment=payment).count() == 0
    assert AuditLog.objects.filter(target_id=str(order.pk), action="event.order_paid").count() == int(not full)
    assert AuditLog.objects.filter(target_id=str(order.pk), action="event.order_unfulfilled").count() == int(full)
    # The sweep's own progress marker moves on every run; it is not the order's data.
    def settled_state():
        return {label: row for label, row in domain_snapshot().items() if label != "events.EventProgrammeSweepCursor"}
    before = settled_state()
    assert settle_paid_order(order.pk) is None
    assert sweep_order_checkouts_task() == 0
    assert missed_settlements(50) == []
    assert settled_state() == before


@pytest.mark.parametrize("currency,entered,gross", [("jpy", "30.50", "31"), ("kwd", "30.005", "30.01"),
    ("usd", "30.005", "30.01")])
def test_untaxed_settlement_uses_ledger_currency_quantization(currency, entered, gross):
    order = SimpleNamespace(total=Decimal(entered), currency=currency)
    payment = SimpleNamespace(amount=Decimal(gross), tax_snapshot=None)
    assert _matches_order_amount(order, payment) is True
    payment.amount += Decimal("1")
    assert _matches_order_amount(order, payment) is False


@pytest.mark.parametrize("field,value", [("entered_amount", "29.00"), ("gross", "35.41"), ("currency", "eur")])
def test_frozen_amount_mismatch_is_refused_before_writes(field, value, django_capture_on_commit_callbacks):
    """Keep amount validation as well as the pass-20 payer/resource/status guards."""
    from rest_framework.exceptions import NotFound
    from apps.events.orders_settlement import _settle_event
    from tests.modules.test_switch_matrix_objects_ev_support import no_writes

    space, event, staff, ticket = ticketed_event(amount=30)
    buyer = verified("wrong-frozen-amount")
    space.enabled_features += ["billing.tax"]
    space.save(update_fields=["enabled_features"])
    MakerspaceTaxSettings.objects.create(makerspace=space, mode="single", tax_name="VAT",
        rate_bps=1800, prices_include_tax=False)
    order, payment = place_order(event, member=buyer, actor=buyer,
        request={"tickets": [{"ticket_type_id": ticket.pk, "quantity": 1}]})
    with django_capture_on_commit_callbacks(execute=False):
        settle_offline(payment, staff)
    # Supply a hostile frozen observation without modifying immutable ledger rows.
    from unittest.mock import patch
    payment.refresh_from_db()
    if field == "gross":
        payment.tax_snapshot["figures"][field] = value
    else:
        payment.tax_snapshot[field] = value
    before = domain_snapshot()
    with patch("apps.events.orders_settlement.order_payment", return_value=payment), no_writes():
        with pytest.raises(NotFound) as caught:
            _settle_event(event, actor=buyer, order_id=order.pk)
    assert (caught.value.status_code, caught.value.get_codes()) == (404, "not_found")
    assert domain_snapshot() == before

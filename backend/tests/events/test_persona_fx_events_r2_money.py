"""persona-fx-events-r2 F1/F2, database-free: the pay window stands alone; event revenue arithmetic.

`allocate` is the one rule the event revenue report and the per-event finance rows share for series-pass money:
a refund goes first to the occurrences its refund case's dues name, the rest is split evenly (remainder cents on
the first occurrence). These tests drive it, and the report's per-row split, with plain values.
"""

from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from apps.operations import reports_event_revenue as revenue
from apps.payments.event_pass_attribution import allocate, attribute_pass_rows, refund_id_of, split_by_weights
from apps.payments.finance_rows import MoneyRow

D = Decimal


def test_the_pay_window_no_longer_needs_ticket_orders():
    from apps.makerspaces.capabilities import FEATURES
    definition = FEATURES["events.pay_window"]
    assert "events.orders" not in definition.requires_features
    assert definition.default_enabled is False  # decision 2142: the default is unchanged
    assert "registered directly" in definition.description


def test_split_by_weights_is_proportional_and_adds_back():
    assert split_by_weights(D("10.00"), "eur", [D("8"), D("2")]) == [D("8.00"), D("2.00")]
    shares = split_by_weights(D("10.00"), "eur", [D("1"), D("1"), D("1")])
    assert shares == [D("3.34"), D("3.33"), D("3.33")] and sum(shares) == D("10.00")
    assert split_by_weights(D("5.00"), "eur", [D("0")]) == []


def test_without_dues_a_pass_refund_is_split_evenly_with_the_remainder_first():
    assert allocate(D("10.00"), "eur", [1, 2, 3]) == [(1, D("3.34")), (2, D("3.33")), (3, D("3.33"))]


def test_a_cancelled_occurrence_refund_lands_on_that_occurrence_only():
    assert allocate(D("8.00"), "eur", [11, 12, 13, 14], [(13, D("8.00"))]) == [(13, D("8.00"))]


def test_a_refund_above_its_dues_spreads_only_the_rest():
    # 8.00 owed for occurrence 13, staff refunded 12.00: 4.00 is split over all four.
    assert allocate(D("12.00"), "eur", [11, 12, 13, 14], [(13, D("8.00"))]) == [
        (13, D("9.00")), (11, D("1.00")), (12, D("1.00")), (14, D("1.00"))]


def test_a_partial_approval_is_shared_by_due_amount():
    # Two cancelled occurrences on one case (6.00 and 2.00), staff approved 4.00.
    shares = allocate(D("4.00"), "eur", [11, 12, 13], [(11, D("6.00")), (13, D("2.00"))])
    assert shares == [(11, D("3.00")), (13, D("1.00"))]


def test_with_no_own_occurrences_everything_goes_to_the_pinned_events():
    assert allocate(D("5.00"), "jpy", [], [(7, D("3")), (8, D("1"))]) == [(7, D("4")), (8, D("1"))]
    assert allocate(D("5.00"), "eur", []) == []


def test_refund_id_is_read_from_the_finance_row_id():
    assert refund_id_of(SimpleNamespace(row_id="refund:42")) == 42
    assert refund_id_of(SimpleNamespace(row_id="manual_settlement:42")) is None
    assert refund_id_of(SimpleNamespace(row_id="")) is None


def _row(**kw):
    base = dict(at=None, column="refunds", domain="events", currency="eur", amount=D("8.00"),
                subject_type="event_order", subject_id=7, event_id=None, row_id="refund:90")
    return MoneyRow(**{**base, **kw})


def test_finance_rows_put_a_pass_refund_on_the_occurrence_its_due_names():
    with mock.patch("apps.payments.event_pass_attribution.pass_occurrences", return_value={7: [11, 12, 13, 14]}), \
            mock.patch("apps.payments.event_pass_attribution.pinned_refunds", return_value={90: [(13, D("8.00"))]}):
        out = list(attribute_pass_rows(SimpleNamespace(), [_row(), _row(column="income", row_id="charge:7",
                                                                         amount=D("40.00"))]))
    assert [(r.column, r.event_id, r.amount) for r in out] == [
        ("refunds", 13, D("8.00")),
        ("income", 11, D("10.00")), ("income", 12, D("10.00")), ("income", 13, D("10.00")), ("income", 14, D("10.00"))]


def test_report_shares_a_pass_charge_and_its_discount_evenly():
    source = {"row_kind": "charge", "currency": "eur", "amount": D("30.01"), "owed_amount": 0, "row_id": 5}
    targets = list(zip([1, 2, 3, 4], [D("1.00"), D("0.50"), D("0.50"), D("0.50")]))
    shares = revenue._shares(source, targets, {})
    assert [(e, d, s["amount"]) for e, d, s in shares] == [
        (1, D("1.00"), D("7.51")), (2, D("0.50"), D("7.50")), (3, D("0.50"), D("7.50")), (4, D("0.50"), D("7.50"))]


def test_report_puts_a_refund_on_its_pinned_occurrence():
    source = {"row_kind": "refund", "currency": "eur", "refunded_amount": D("8.00"), "row_id": 90}
    targets = [(1, D(0)), (2, D(0)), (3, D(0)), (4, D(0))]
    assert revenue._shares(source, targets, {90: [(3, D("8.00"))]}) == [(3, D(0), {"refunded_amount": D("8.00")})]
    even = revenue._shares({**source, "row_id": 91}, targets, {90: [(3, D("8.00"))]})
    assert [s["refunded_amount"] for _e, _d, s in even] == [D("2.00")] * 4


def test_report_reads_each_event_income_type_with_its_own_sql_filter():
    assert revenue.SUBJECT_TYPES == ("event_registration", "event_order", "submission_fee", "team_registration")
    seen = []

    def sources(space_id, *, date_range=None, subject_type=None):
        seen.append(subject_type)
        return iter(())

    space = SimpleNamespace(pk=3)
    with mock.patch.object(revenue, "report_spaces", return_value=[space]), \
            mock.patch.object(revenue, "_subjects", return_value={}), \
            mock.patch.object(revenue, "pinned_refunds", return_value={}), \
            mock.patch.object(revenue, "finance_sources", side_effect=sources), \
            mock.patch("apps.events.models.Event.objects") as events:
        events.filter.return_value.values_list.return_value = []
        revenue.build_event_revenue(3)
    assert seen == list(revenue.SUBJECT_TYPES)

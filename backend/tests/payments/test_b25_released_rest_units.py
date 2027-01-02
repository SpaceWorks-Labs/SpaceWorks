"""backend-B25-r6 F1 and r7 F1-F3: a late refund pays its case what it asked then; the rest, and the
places it names, move to a new case. No database."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock

import pytest

from apps.events import orders_refund_places, orders_returned
from apps.events.models import EventOrderDue
from apps.payments import event_pass_attribution, refund_case_filters
from apps.payments import services_refund_cases as cases_module
from apps.payments.models import Refund, RefundCase
from apps.payments.price_drop import SOURCES
from apps.tenant_migration import semantic_finance

WHEN = datetime(2026, 1, 1, tzinfo=timezone.utc)
BEFORE, AFTER = WHEN - timedelta(hours=1), WHEN + timedelta(hours=1)
DROP = {"source": sorted(SOURCES)[0], "item": "registration:77", "share": "20"}  # place 13
EXPLICIT = {"rule": "explicit_share", "share": "20"}
A = NS(pk=1, amount=D(40), status="succeeded", amends_id=None, capture_payment_key="")


def _setup(monkeypatch, *, balance="1000"):
    rows, opened = MagicMock(), Mock(side_effect=lambda **fields: NS(pk=10, payment_id=1, **fields))
    rows.filter.return_value.exists.return_value = True
    rows.create = opened
    monkeypatch.setattr(RefundCase, "objects", rows)
    monkeypatch.setattr(cases_module, "record_case", Mock())
    monkeypatch.setattr(cases_module, "_notify", Mock())
    monkeypatch.setattr(cases_module, "refundable_balance", lambda _payment: D(balance))
    monkeypatch.setattr(cases_module, "round_down", lambda amount, _currency: amount)
    return opened


def _due(pk, seat, amount="20", created=BEFORE, event=None):
    return NS(pk=pk, seat_id=seat, amount=D(amount), kind="seat_cancelled", created_at=created, event_id=event)


def _case(pk=9, *, due, at_release=40, refund_id=1, kind="due", released_kind="due", shares=(), dues=(),
          status="approval_failed", released_shares=2):
    return NS(pk=pk, payment_id=1, payment=NS(currency="usd"), kind=kind, area="events",
              reason_code="member_request", refund_id=refund_id, due_amount=D(due), save=Mock(), status=status,
              policy_snapshot={"shares": list(shares)}, event_order_dues=NS(all=lambda: list(dues)),
              released=({"due_amount": str(at_release), "kind": released_kind, "shares": released_shares}, WHEN))


def _new(opened):
    fields = opened.call_args.kwargs
    return NS(pk=10, payment_id=1, status="open", refund_id=fields["refund_id"], due_amount=fields["due_amount"],
              policy_snapshot=fields["policy_snapshot"], event_order_dues=NS(all=lambda: []))


@pytest.mark.parametrize(("case", "rest", "points_at"), [
    (dict(due=60), 20, None),
    (dict(due=60, at_release=60), None, None),  # staff approved 40 of 60 on purpose: the 20 stays closed
    (dict(due=100, at_release=0, released_kind="request"), 60, None),  # replaced by a cancellation
    (dict(due=70, refund_id=4), 30, 4),  # a refund the provider took back joined it
])
def test_only_what_was_added_after_the_release_stays_open(monkeypatch, case, rest, points_at):
    opened, case = _setup(monkeypatch), _case(**case)

    cases_module.approve_released_cases([case], A, actor=None)

    assert (case.status, case.refund) == ("approved", A)
    if rest is None:
        return opened.assert_not_called()
    assert (opened.call_args.kwargs["due_amount"], opened.call_args.kwargs["refund_id"]) == (rest, points_at)


def test_each_place_is_counted_once_after_the_split(monkeypatch):
    """Places 11, 12, 13: 11 cancelled and 13 cheaper (40, released), then 12 cancelled, then the late 40."""
    opened = _setup(monkeypatch)
    dues = [_due(101, 11), _due(102, 12, created=AFTER)]
    case = _case(due=60, shares=[EXPLICIT, DROP, EXPLICIT], dues=dues)

    cases_module.approve_released_cases([case], A, actor=None)
    rest = _new(opened)
    case.refund_id = A.pk
    back = orders_returned.tally([A], [case, rest], {}, {77: 13})

    assert case.policy_snapshot["moved_due_ids"] == [102] and rest.policy_snapshot["due_ids"] == [102]
    assert (back.of(11), back.of(12), back.of(13), back.unknown) == (20, 20, 20, 0)
    assert (back.lowered(13), back.lowered(11)) == (20, 0)


def test_a_late_refund_of_a_case_approved_again_names_only_what_it_was_sent_for(monkeypatch):
    case = _case(due=60, refund_id=2, status="approved", shares=[EXPLICIT, DROP, EXPLICIT],
                 dues=[_due(101, 11), _due(102, 12, created=AFTER)])
    refunds, cases, named, order, orders = MagicMock(), MagicMock(), Mock(), MagicMock(), MagicMock()
    refunds.filter.return_value.values_list.return_value = [(1, None), (2, None)]
    cases.filter.return_value.prefetch_related.return_value = [case]
    order.seats.filter.return_value.values_list.return_value = [(77, 13)]
    orders.objects.filter.return_value.first.return_value = order
    monkeypatch.setattr(Refund, "objects", refunds)
    monkeypatch.setattr(RefundCase, "objects", cases)
    monkeypatch.setattr(orders_refund_places, "EventOrder", orders)
    monkeypatch.setattr(orders_returned, "named_places", lambda _payment: {})
    monkeypatch.setattr(orders_refund_places, "name_places", named)
    refund = NS(pk=1, amount=D(40), payment=NS(subject_id=5, makerspace_id=1))

    orders_refund_places.name_from_case(refund, case, case.released, actor=None)

    assert named.call_args.args[1] == [(11, D(20), False), (13, D(20), True)]


def test_each_pass_refund_is_its_own_events(monkeypatch):
    """A pass over events 1, 2 and 3: 1 cancelled (released), 2 cancelled, the late 40, then 20."""
    opened = _setup(monkeypatch)
    dues = [_due(101, None, "40", event=1), _due(102, None, "20", created=AFTER, event=2)]
    case = _case(due=60, released_shares=1, shares=[EXPLICIT, EXPLICIT], dues=dues)
    cases_module.approve_released_cases([case], A, actor=None)
    case.refund_id = A.pk
    rest = _new(opened)
    rest.refund_id = 2
    cases, rows = MagicMock(), MagicMock()
    cases.filter.return_value.prefetch_related.return_value = [case, rest]
    rows.filter.side_effect = lambda **where: NS(order_by=lambda _key: NS(values_list=lambda *_: [
        (due.pk, due.event_id, due.amount) for due in dues if due.pk in where["pk__in"]]))
    monkeypatch.setattr(RefundCase, "objects", cases)
    monkeypatch.setattr(EventOrderDue, "objects", rows)

    pinned = event_pass_attribution.pinned_refunds(NS(pk=1))

    assert pinned == {1: [(1, D(40))], 2: [(2, D(20))]}
    assert event_pass_attribution.allocate(D(40), "usd", [1, 2, 3], pinned[1]) == [(1, D(40))]
    # The refund queue filtered by event 2 lists the open case, not the closed one.
    rows.filter.side_effect = None
    cases.filter.return_value.filter.return_value.prefetch_related.return_value = [case, rest]
    assert refund_case_filters._cases_with_a_due(EventOrderDue, 1, 2) == [10]


def test_a_moved_space_translates_the_moved_due_ids():
    pk_map = NS(lookup=lambda model, pk: {("EventOrderDue", 102): 501}[(model.__name__, pk)])

    for snapshot in ({"due_ids": [102]}, {"moved_due_ids": [102], "shares": []}):
        moved = semantic_finance.remap_refund_snapshot(snapshot, pk_map)

        assert [moved[key] for key in moved if key != "shares"] == [[501]]

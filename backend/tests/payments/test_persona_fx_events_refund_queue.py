"""persona-fx-events F10: the staff refund queue narrows to one event through each case's subject."""

from unittest import mock

import pytest

from apps.payments import refund_case_filters
from apps.payments.serializers_refund_cases import RefundCaseFilterSerializer


def test_event_id_is_a_validated_positive_integer():
    ok = RefundCaseFilterSerializer(data={"status": "open", "event_id": "9"})
    assert ok.is_valid(), ok.errors
    assert ok.validated_data == {"status": "open", "event_id": 9}
    assert not RefundCaseFilterSerializer(data={"event_id": "0"}).is_valid()
    assert not RefundCaseFilterSerializer(data={"event_id": "nine"}).is_valid()


def test_plain_filters_never_reach_the_orm_as_event_id(monkeypatch):
    rows = mock.MagicMock()
    narrowed = rows.filter.return_value
    seen = []
    monkeypatch.setattr(refund_case_filters, "for_event", lambda got, space, event: seen.append((got, space, event)) or "evt")
    assert refund_case_filters.filter_cases(rows, 4, {"status": "open"}) is narrowed
    rows.filter.assert_called_once_with(status="open")
    assert seen == []
    assert refund_case_filters.filter_cases(rows, 4, {"status": "open", "event_id": 9}) == "evt"
    assert seen == [(narrowed, 4, 9)]


def test_without_the_events_app_an_event_filter_lists_nothing(monkeypatch):
    monkeypatch.setattr(refund_case_filters.apps, "is_installed", lambda label: False)
    rows = mock.MagicMock()
    assert refund_case_filters.for_event(rows, 4, 9) is rows.none.return_value


@pytest.mark.django_db
def test_the_event_filter_lists_registration_and_order_cases_of_that_event_only():
    from apps.events.models import EventOrder
    from apps.payments.services_refund_cases import open_due_case
    from apps.payments.services_refund_partial import add_due_share
    from tests.payments.refund_case_helpers import base, charge, member, paid_event, registration, space_with_currency
    from tests.return_helpers import authenticated_client, make_member

    space, other_space = space_with_currency("fx-f10"), space_with_currency("fx-f10-other")
    staff = make_member("fx-f10-sm", space)
    event, other_event, foreign_event = paid_event(space), paid_event(space), paid_event(other_space)
    cases = []
    for n in range(3):
        user = member(f"fx-f10-r{n}", space)
        cases.append(open_due_case(charge(space, user, subject_id=registration(event, user).pk),
                                   reason_code="event_cancelled", actor=None))
    buyer = member("fx-f10-buyer", space)
    order = EventOrder.objects.create(makerspace=space, event=event, buyer=buyer, currency="usd", total=20,
                                      subtotal=20, pricing_snapshot={})
    cases.append(add_due_share(charge(space, buyer, subject_type="event_order", subject_id=order.pk),
                               amount=20, reason_code="event_cancelled", actor=None))
    elsewhere = member("fx-f10-elsewhere", space)
    open_due_case(charge(space, elsewhere, subject_id=registration(other_event, elsewhere).pk),
                  reason_code="event_cancelled", actor=None)
    client = authenticated_client(staff)
    listed = client.get(f"{base(space)}/refund-cases", {"status": "open", "event_id": event.pk})
    assert listed.status_code == 200, listed.data
    assert {row["id"] for row in listed.data["results"]} == {case.pk for case in cases}
    assert listed.data["count"] == 4
    assert client.get(f"{base(space)}/refund-cases", {"status": "open"}).data["count"] == 5
    # Another tenant's event narrows to nothing; it never widens the actor's queue.
    assert client.get(f"{base(space)}/refund-cases", {"event_id": foreign_event.pk}).data["count"] == 0
    assert client.get(f"{base(space)}/refund-cases", {"event_id": "x"}).status_code == 400


def test_events_models_are_imported_lazily_so_the_ledger_survives_an_events_tombstone():
    with open(refund_case_filters.__file__, encoding="utf-8") as handle:
        module_level = handle.read().split("def for_event")[0]
    assert "apps.events" not in module_level.replace('"apps.events"', "")

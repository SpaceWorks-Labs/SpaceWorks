from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.bookings.models import Booking
from apps.events.models import EventRegistration
from apps.makerspaces.models import MembershipTerm
from apps.payments.models import Payment
from apps.payments.refund_policy import reference_time
from apps.payments.refund_policy_membership import term_for_payment


@pytest.mark.parametrize(("subject_type", "model", "scope_field"), [
    (Payment.SubjectType.EVENT_REGISTRATION, EventRegistration, "event__makerspace_id"),
    (Payment.SubjectType.EVENT_DEPOSIT, EventRegistration, "event__makerspace_id"),
    (Payment.SubjectType.BOOKING, Booking, "space__makerspace_id"),
])
def test_refund_reference_lookup_requires_the_payments_makerspace(monkeypatch, subject_type, model, scope_field):
    rows = Mock()
    rows.values.return_value.first.return_value = None
    rows.values_list.return_value.first.return_value = None
    lookup = Mock(return_value=rows)
    monkeypatch.setattr(model.objects, "filter", lookup)
    payment = SimpleNamespace(subject_type=subject_type, subject_id=42, makerspace_id=7)

    assert reference_time(payment) is None
    lookup.assert_called_once_with(pk=42, **{scope_field: 7})


@pytest.mark.parametrize(("subject_type", "lookup_field"), [
    (Payment.SubjectType.MEMBERSHIP_TERM, "renewed_from_id"),
    (Payment.SubjectType.MEMBERSHIP_TERM_START, "pk"),
    (Payment.SubjectType.MEMBERSHIP_REQUEST, "admission_request_id"),
])
def test_refund_term_lookup_requires_the_payments_makerspace(monkeypatch, subject_type, lookup_field):
    rows = Mock()
    rows.filter.return_value.first.return_value = None
    rows.filter.return_value.order_by.return_value.first.return_value = None
    monkeypatch.setattr(MembershipTerm.objects, "select_related", lambda *fields: rows)
    payment = SimpleNamespace(subject_type=subject_type, subject_id=42, makerspace_id=7)

    assert term_for_payment(payment) is None
    rows.filter.assert_called_once_with(membership__makerspace_id=7, **{lookup_field: 42})

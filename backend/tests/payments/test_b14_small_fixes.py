"""B14-F6, F7, F9, F10 and F11 without a database."""
from contextlib import nullcontext
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.db import IntegrityError
from rest_framework import serializers

from apps.payments import refund_policy
from apps.payments.donations import serializers_sponsors, sponsors
from apps.payments.event_payouts import views_member
from apps.payments.models import Refund
from apps.payments.models_capture_flags import PaymentCaptureFlag as Flag


def _charge(amount, captured=None, resolution=""):
    flags = [] if captured is None else [Flag(kind=Flag.Kind.MISMATCH, captured_amount=Decimal(captured),
                                              resolution=resolution)]
    return SimpleNamespace(amount=Decimal(amount), currency="usd", capture_flags=SimpleNamespace(all=lambda: flags),
                           disputes=SimpleNamespace(all=lambda: []),
                           refund_cases=SimpleNamespace(all=lambda: []))


@pytest.mark.parametrize("captured, refunded, balance", [
    ("150.00", "0", "150.00"),
    ("150.00", "50.00", "100.00"),  # the excess came back: the whole charge is still held
    ("90.00", "0", "90.00"),
    (None, "0", "100.00"),
])
def test_a_mismatched_capture_is_refundable_up_to_what_was_captured(monkeypatch, captured, refunded, balance):
    monkeypatch.setattr(Refund, "counted_total", lambda *a, **k: Decimal(refunded))
    assert refund_policy.refundable_balance(_charge("100.00", captured)) == Decimal(balance)


@pytest.mark.parametrize("refunded_here, principal", [
    (None, "100.00"),  # the excess was returned in the provider's dashboard
    ("50.00", "150.00"),  # it was refunded here first, so it must not be taken off twice
    ("70.00", "150.00"),
])
def test_an_acknowledged_difference_is_not_taken_off_twice(monkeypatch, refunded_here, principal):
    rows = Mock()
    rows.filter.return_value.aggregate.return_value = {"total": refunded_here and Decimal(refunded_here)}
    monkeypatch.setattr(Refund, "objects", rows)
    charge = _charge("100.00", "150.00", Flag.Resolution.ACKNOWLEDGED)
    assert refund_policy.refund_principal(charge) == Decimal(principal)


@pytest.mark.parametrize("captured, counted, due, already", [
    ("150.00", "50.00", "100.00", "0.00"),
    ("90.00", "0", "90.00", "0.00"),
])
def test_a_full_refund_after_a_mismatch_is_what_is_held(monkeypatch, captured, counted, due, already):
    monkeypatch.setattr(Refund, "counted_total", lambda *a, **k: Decimal(counted))
    owed, snapshot = refund_policy.assess(_charge("100.00", captured), reason_code="event_cancelled")
    assert owed == Decimal(due)
    assert Decimal(snapshot["already_refunded"]) == Decimal(already)


def test_a_duplicate_tier_name_is_a_400(monkeypatch):
    monkeypatch.setattr(serializers_sponsors.transaction, "atomic", lambda: nullcontext())
    write = Mock(side_effect=IntegrityError('violates unique constraint "sponsor_tier_name_unique"'))
    with pytest.raises(serializers.ValidationError) as error:
        serializers_sponsors.TierSerializer()._unique_name(write, {})
    assert list(error.value.detail) == ["name"]


@pytest.mark.parametrize("currency, amount", [("usd", "100.005"), ("jpy", "100.50")])
def test_a_sponsor_amount_the_currency_cannot_pay_is_refused(monkeypatch, currency, amount):
    monkeypatch.setattr(sponsors, "require_fundraising_locked", lambda *a, **k: SimpleNamespace(pk=1))
    objects = Mock()
    objects.select_for_update.return_value.get.return_value = SimpleNamespace(pk=2, archived_at=None, name="S")
    monkeypatch.setattr(sponsors.Sponsor, "objects", objects)
    monkeypatch.setattr("apps.payments.donations.services.space_currency", lambda space: currency)
    created = Mock()
    monkeypatch.setattr(sponsors.SponsorshipCharge, "objects", created)
    with pytest.raises(sponsors.DonationRefused):
        sponsors.raise_charge.__wrapped__(SimpleNamespace(pk=2, makerspace_id=1), actor=None, amount=Decimal(amount))
    created.create.assert_not_called()


def test_the_member_payout_list_never_authorizes_row_by_row(monkeypatch):
    actor = SimpleNamespace(pk=5)
    rows = Mock()
    for name in ("filter", "exclude", "select_related", "order_by"):
        getattr(rows, name).return_value = rows
    monkeypatch.setattr(views_member.EventPayoutObligation, "objects", rows)
    memberships = Mock()
    monkeypatch.setattr(views_member.MakerspaceMembership, "objects", memberships)
    monkeypatch.setattr(views_member, "servable_q", lambda path: None)
    monkeypatch.setattr(views_member, "require_payout_session", lambda request: actor)
    monkeypatch.setattr(views_member, "require_member_account", lambda actor: None)
    monkeypatch.setattr(views_member, "origin_scoped_makerspace_id", lambda request: 9)
    monkeypatch.setattr(views_member, "obligation", Mock(side_effect=AssertionError("per-row authority")))
    monkeypatch.setattr(views_member, "summary", lambda row, **kwargs: row)
    monkeypatch.setattr(views_member, "paginate", lambda request, found, project: project("row-in-space-a"))

    assert views_member.MemberPayoutListView().get(object()) == "row-in-space-a"
    memberships.filter.assert_called_once_with(user=actor)
    memberships.filter.return_value.exclude.assert_called_once_with(status="active")
    rows.filter.assert_any_call(makerspace_id=9)
    assert "makerspace_id__in" in rows.exclude.call_args.kwargs

"""Audit backend-B06, database-free: self-approval refusal, credit splitting, unshipped pack keys."""
from unittest.mock import create_autospec
from contextlib import nullcontext
from decimal import Decimal
from types import SimpleNamespace

import pytest

from apps.makerspaces import space_pack_export, volunteer_credit, volunteer_hours
from apps.makerspaces.capabilities import FEATURES
from apps.makerspaces.community_policy import CommunityError


def _refused(call):
    with pytest.raises(CommunityError) as error:
        call()
    assert (error.value.error_code, error.value.status_code) == ("self_verification_forbidden", 403)


def test_f1_staff_cannot_log_approved_hours_for_themselves(monkeypatch):
    monkeypatch.setattr(volunteer_hours, "_require_member", lambda *args: None)
    monkeypatch.setattr(volunteer_hours, "_check", lambda *args: None)
    person = SimpleNamespace(pk=7)
    _refused(lambda: volunteer_hours.log_hours(person, SimpleNamespace(pk=1), person, minutes=60,
                                              worked_on=None, by_staff=True))


def test_f1_nobody_approves_their_own_pending_entry_read_under_the_lock(monkeypatch):
    row = SimpleNamespace(member_id=7, status="pending")
    locked = SimpleNamespace(select_for_update=lambda **kw: SimpleNamespace(get=lambda: row))
    monkeypatch.setattr(volunteer_hours, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(volunteer_hours, "lock_related_makerspaces", create_autospec(volunteer_hours.lock_related_makerspaces, side_effect=lambda *args, **kw: locked))
    # The stale object handed in names somebody else: only the locked row counts.
    stale = SimpleNamespace(pk=3, member_id=99)
    _refused(lambda: volunteer_hours.review_entry(SimpleNamespace(pk=7), stale, approve=True))
    assert row.status == "pending"


def test_f2_a_split_free_days_credit_keeps_exactly_the_unused_value(monkeypatch):
    fields = dict(makerspace=None, member=None, created_by=None)
    credits = [SimpleNamespace(pk=1, kind="discount", amount=Decimal("299.00"), days=0, currency="usd", **fields),
               SimpleNamespace(pk=2, kind="free_days", amount=Decimal("0"), days=3, currency="", **fields)]
    created = []
    query = SimpleNamespace(select_for_update=lambda: SimpleNamespace(order_by=lambda *args: credits))
    monkeypatch.setattr(volunteer_credit, "volunteer_on", lambda space: True)
    monkeypatch.setattr(volunteer_credit, "available_credits", lambda *args: query)
    monkeypatch.setattr(volunteer_credit, "VolunteerCredit", SimpleNamespace(
        objects=SimpleNamespace(create=lambda **values: created.append(values))))

    net, used = volunteer_credit.reduce_charge(None, None, Decimal("300.00"), "USD", term_days=30)

    assert net == 0 and used == [(1, Decimal("299.00")), (2, Decimal("1.00"))]
    [rest] = created
    assert (rest["kind"], rest["amount"], rest["days"], rest["currency"]) == ("discount", Decimal("29.00"), 0, "usd")
    assert used[1][1] + rest["amount"] == Decimal("30.00")


def test_f3_a_pack_leaves_out_unshipped_keys_and_the_features_that_need_them(monkeypatch):
    feature, parent = next((key, item.parent_module) for key, item in FEATURES.items()
                           if item.parent_module and not item.requires_modules and not item.requires_features)
    monkeypatch.setattr(space_pack_export, "module_available", lambda key: key != parent)
    space = SimpleNamespace(enabled_modules=["public_inventory", parent, "legacy_unknown"],
                            enabled_features=[feature])

    modules, hidden_modules, hidden_features = space_pack_export.split_unshipped(space)

    assert modules == ["public_inventory"]
    assert hidden_modules == [parent, "legacy_unknown"] and hidden_features == [feature]

"""Exact rail availability and finance ledger service contracts."""

from datetime import date
from decimal import Decimal
from unittest.mock import Mock

import pytest

from apps.audit.models import AuditLog
from apps.makerspaces import membership_plan_payment_mode
from apps.payments import ledger_entries
from apps.payments.availability import online_payments_enabled_for
from apps.payments.finance_scope import FinanceView
from apps.payments.models import OpeningBalance, Payment
from apps.payments.tax.fy import fy_start
from apps.tenant_migration import gate_runtime
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from tests.l5_local.helpers import dues, setup
from tests.payments.test_finance_receipt_branches_cx4 import expense
from tests.payments.test_models import configured_settings
from tests.return_helpers import enable_online_rail, make_member, make_space

pytestmark = pytest.mark.django_db


def test_an_unmapped_charge_subject_has_no_online_rail():
    space = make_space("mut-final-rail-unknown")
    payment = Payment(makerspace=space, subject_type="legacy_unmapped_subject")

    assert online_payments_enabled_for(payment) is False


@pytest.mark.parametrize(
    ("blocked", "expected"), [(True, False), (False, True)], ids=["blocked", "allowed"]
)
def test_charge_rail_availability_respects_the_payment_block(monkeypatch, blocked, expected):
    space, _, payer = setup("mut-final-rail")
    payment = dues(space, payer)
    enable_online_rail(space, "membership")
    configured_settings(space)
    rail_blocked = Mock(return_value=blocked)
    monkeypatch.setattr(membership_plan_payment_mode, "rail_blocked", rail_blocked)

    assert online_payments_enabled_for(payment) is expected
    rail_blocked.assert_called_once_with(payment.pk)


def test_scoped_entries_reuses_explicit_view_and_resolves_default_once(monkeypatch):
    space = make_space("mut-final-ledger-home")
    actor = make_member("mut-final-ledger-manager", space)
    other = make_space("mut-final-ledger-other")
    other_actor = make_member("mut-final-ledger-other-manager", other)
    inventory = expense(space, actor, source_id="home-inventory")
    bookings = expense(space, actor, domain="bookings", source_id="home-booking")
    expense(other, other_actor, source_id="foreign-inventory")
    resolve_view = Mock(wraps=ledger_entries.finance_view)
    monkeypatch.setattr(ledger_entries, "finance_view", resolve_view)

    explicit_view = FinanceView(domains=frozenset({"inventory"}))
    explicit = ledger_entries.scoped_entries(actor, space.pk, view=explicit_view)
    assert list(explicit.values_list("pk", flat=True)) == [inventory.pk]
    assert resolve_view.call_count == 0

    default = ledger_entries.scoped_entries(actor, space.pk)
    assert list(default.order_by("pk").values_list("pk", flat=True)) == [inventory.pk, bookings.pk]
    resolve_view.assert_called_once_with(actor, space.pk)


@pytest.fixture
def opening_balance_args():
    space = make_space("mut-final-opening")
    actor = make_member("mut-final-opening-manager", space)
    return {
        "actor": actor,
        "makerspace": space,
        "fy_start_date": date(2026, 7, 9),
        "currency": "USD",
        "cash_amount": Decimal("12.30"),
        "bank_amount": Decimal("456.78"),
    }


def test_set_opening_balance_persists_normalized_balance_and_exact_audit(monkeypatch, opening_balance_args):
    space = opening_balance_args["makerspace"]
    actor = opening_balance_args["actor"]
    balances = OpeningBalance.objects.filter(makerspace=space)
    audits = AuditLog.objects.filter(makerspace=space)
    prior_audits = list(audits.order_by("pk").values_list("pk", flat=True))
    real_gate = gate_runtime.assert_write_allowed

    def check_before_write(makerspace_id):
        assert balances.count() == 0
        assert list(audits.order_by("pk").values_list("pk", flat=True)) == prior_audits
        return real_gate(makerspace_id)

    gate = Mock(side_effect=check_before_write)
    monkeypatch.setattr(gate_runtime, "assert_write_allowed", gate)

    row = ledger_entries.set_opening_balance(**opening_balance_args)

    # Every admission check names this space and runs before anything is written (asserted above).
    assert gate.call_args_list and all(item.args == (space.pk,) for item in gate.call_args_list)
    assert type(row) is OpeningBalance
    start = fy_start(space, opening_balance_args["fy_start_date"])
    assert start == date(2026, 4, 1)
    saved = balances.get()
    assert saved.pk == row.pk
    for balance in (row, saved):
        assert (balance.makerspace_id, balance.fy_start, balance.currency) == (space.pk, start, "usd")
        assert (balance.cash_amount, balance.bank_amount, balance.set_by_id) == (
            Decimal("12.30"), Decimal("456.78"), actor.pk,
        )
    assert list(audits.exclude(pk__in=prior_audits).values_list(
        "action", "makerspace_id", "target_type", "target_id", "actor_id", "meta"
    )) == [(
        "ledger.opening_balance_set", space.pk, "makerspaces.makerspace", str(space.pk), actor.pk,
        {"fy_start": start.isoformat(), "currency": "usd", "opening_balance_id": row.pk},
    )]


def test_set_opening_balance_gate_refusal_leaves_no_balance_or_audit(monkeypatch, opening_balance_args):
    space = opening_balance_args["makerspace"]
    audits = AuditLog.objects.filter(makerspace=space).order_by("pk").values_list("pk", flat=True)
    prior_audits = list(audits)
    message = "Opening balance writes are frozen."
    gate = Mock(side_effect=SourceMigrationGateClosed(message))
    monkeypatch.setattr(gate_runtime, "assert_write_allowed", gate)

    with pytest.raises(SourceMigrationGateClosed) as refusal:
        ledger_entries.set_opening_balance(**opening_balance_args)

    gate.assert_called_once_with(space.pk)
    assert type(refusal.value) is SourceMigrationGateClosed
    assert (refusal.value.code, str(refusal.value)) == ("tenant_migration_quiesced", message)
    assert OpeningBalance.objects.filter(makerspace=space).count() == 0
    assert list(audits.all()) == prior_audits

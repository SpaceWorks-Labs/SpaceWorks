"""COMP-5: the accounting journal export is balanced, scoped, gated and audited."""

import csv
import io
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.payments import ledger_api
from apps.payments.accounting_export import FIELDS, build_journal, totals
from apps.payments.models import MakerspaceBillingSettings
from apps.payments.models_billing import validate_account_codes
from apps.payments.reconciliation import mark_offline
from apps.payments.services_refunds_offline import record_offline_refund
from tests.l5_local.helpers import client, dues, setup, staff, switch
from tests.return_helpers import settlement_details

pytestmark = pytest.mark.django_db
D = Decimal


def _url(space):
    return f"/api/v1/admin/makerspace/{space.pk}/finance/accounting-export"


def _window():
    today = timezone.localdate()
    return {"date_from": today.isoformat(), "date_to": today.isoformat()}


def _seed(slug):
    space, manager, payer = setup(slug, "finance.ledger")
    charge = dues(space, payer, "100.00")
    mark_offline(charge, manager, settlement_details(reference="CASH-1"))
    charge.refresh_from_db()
    record_offline_refund(charge, amount="30.00", reason="Unused", actor=manager, receipt={
        "method": "cash", "reference": "R-1", "refunded_at": timezone.now().isoformat()})
    ledger_api.record_expense(space, "general", None, "40.00", "inr", "cash", "R-2", None, "manual", "e1", manager,
                              category="rent")
    return space, manager, charge


def _lines(space):
    today = timezone.localdate()
    return build_journal(space, today, today)


def test_journal_balances_and_maps_every_movement_to_two_lines():
    space, _manager, _charge = _seed("acx-balance")
    lines = _lines(space)
    assert len(lines) == 6  # income, refund, expense: two lines each
    assert sum(line.debit for line in lines) == sum(line.credit for line in lines) == D("170.00")
    assert totals(lines) == {"INR": {"debit": "170.00", "credit": "170.00"}}
    by_memo = {}
    for line in lines:
        by_memo.setdefault(line.memo, []).append(line)
    income = by_memo["Income: makerspace_membership"]
    assert {(line.account, line.debit, line.credit) for line in income} == {
        ("1000", D("100.00"), D("0.00")), ("4000", D("0.00"), D("100.00"))}
    refund = by_memo["Refund: makerspace_membership"]
    assert {(line.account, line.debit) for line in refund} == {("4000", D("30.00")), ("1000", D("0.00"))}
    expense = by_memo["Expense: rent"]
    assert {(line.account, line.debit) for line in expense} == {("5000", D("40.00")), ("1000", D("0.00"))}


def test_space_account_codes_override_the_defaults():
    space, _manager, _charge = _seed("acx-codes")
    MakerspaceBillingSettings.objects.update_or_create(makerspace=space, defaults={
        "account_codes": {"income": "4000", "cash": "1000", "online": "1010", "deposit": "2100",
                          "makerspace_membership": "4100", "rent": "6200"}})
    accounts = {line.account for line in _lines(space)}
    assert {"4100", "6200"} <= accounts and "5000" not in accounts


def test_void_ledger_entries_are_not_exported():
    space, manager, _charge = _seed("acx-void")
    from apps.payments.models import LedgerEntry
    ledger_api.void(LedgerEntry.objects.get(makerspace=space), manager, "Mistake")
    assert len(_lines(space)) == 4


def test_csv_download_has_the_documented_columns_and_is_audited():
    space, manager, _charge = _seed("acx-csv")
    response = client(manager).get(_url(space), {**_window(), "output": "csv"})
    assert response.status_code == 200 and response["Content-Type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(response.content.decode())))
    assert tuple(rows[0]) == FIELDS and len(rows) == 7
    entry = AuditLog.objects.get(action="accounting.journal_exported", makerspace=space)
    assert entry.meta["line_count"] == 6 and entry.actor_id == manager.pk


def test_preview_returns_totals_without_an_audit_row():
    space, manager, _charge = _seed("acx-preview")
    body = client(manager).get(_url(space), _window()).json()
    assert body["line_count"] == 6 and body["totals"]["INR"]["debit"] == "170.00"
    assert len(body["preview"]) == 6
    assert not AuditLog.objects.filter(action="accounting.journal_exported").exists()


def test_currency_filter_and_range_validation():
    space, manager, _charge = _seed("acx-filter")
    api = client(manager)
    assert api.get(_url(space), {**_window(), "currency": "usd"}).json()["line_count"] == 0
    assert api.get(_url(space), {"date_from": "2026-02-01", "date_to": "2026-01-01"}).status_code == 400
    assert api.get(_url(space), {"date_from": "2024-01-01", "date_to": "2026-01-01"}).status_code == 400
    assert api.get(_url(space), {"date_from": "2026-01-01"}).status_code == 400
    assert api.get(_url(space), {**_window(), "currency": "rupee"}).status_code == 400


def test_a_past_window_excludes_todays_money():
    space, manager, _charge = _seed("acx-window")
    body = client(manager).get(_url(space), {"date_from": "2020-01-01", "date_to": "2020-01-31"}).json()
    assert body["line_count"] == 0 and body["totals"] == {}


def test_only_finance_staff_may_export_and_the_switch_hides_it():
    space, manager, _charge = _seed("acx-gate")
    area = staff("acx-gate", space, "inventory_manager")
    member = staff("acx-gate", space, "member")
    assert client(area).get(_url(space), _window()).status_code in (403, 404)
    assert client(member).get(_url(space), _window()).status_code in (403, 404)
    assert client(manager).get(_url(space), _window()).status_code == 200
    switch(space, "finance.ledger", on=False)
    assert client(manager).get(_url(space), _window()).status_code == 404


def test_another_space_cannot_read_this_spaces_journal():
    space, _manager, _charge = _seed("acx-iso-a")
    _other, outsider, _payer = setup("acx-iso-b", "finance.ledger")
    assert client(outsider).get(_url(space), _window()).status_code in (403, 404)
    assert _lines(_other) == []


def test_account_code_keys_for_the_export_validate_and_junk_is_refused():
    validate_account_codes({"bank": "1020", "rent": "6200", "other_income": "4900", "payout": "5100"})
    with pytest.raises(ValidationError):
        validate_account_codes({"nonsense": "1"})
    with pytest.raises(ValidationError):
        validate_account_codes({"rent": ""})


def test_a_device_is_refused_for_its_session_before_it_learns_a_role_or_a_switch():
    """The journal holds payout money, which a device never reads (224c/226g): every device gets the same answer."""
    from tests.modules.switch_matrix_object_helpers import client_for

    space, manager, _charge = _seed("acx-device")
    area = staff("acx-device", space, "inventory_manager")

    def answers():
        found = [client_for(person, space, True).get(_url(space), _window()) for person in (manager, area)]
        return [(answer.status_code, answer.data["code"]) for answer in found]

    assert answers() == [(403, "full_session_required")] * 2
    switch(space, "finance.ledger", on=False)
    assert answers() == [(403, "full_session_required")] * 2
    assert client(area).get(_url(space), _window()).data["code"] != "full_session_required"

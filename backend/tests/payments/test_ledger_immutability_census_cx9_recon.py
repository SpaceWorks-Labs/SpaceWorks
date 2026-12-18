"""CX9 C6 cell 192 (payments_ledger): append-only guards on every ledger table, from the live catalog.

Population (drift-guarded): every concrete model of the ``payments`` app. For each table the live
Postgres catalog gives the BEFORE ROW triggers guarding UPDATE and DELETE; ``GUARDED`` pins exactly
which events each ledger table refuses, and every other table is a decided mutable/state table with
a reason. A model without a classification, a guard that disappears or a new unreviewed guard fails.
Behaviour: a raw UPDATE of a settlement receipt and a raw DELETE are refused with SQLSTATE P0001 and
the row is unchanged. Corrections-as-amends, gapless tax numbers under concurrent issuers,
decline-never-moves-money and the terminal-payment rules are cited exact proofs.
"""
import json
import re

import pytest
from django.apps import apps
from django.db import connection, transaction
from django.db.utils import DatabaseError

from tests.census.cited_proofs_cx9_recon import assert_cited
from tests.payments.ledger_tables_cx9_recon import GUARDED, MUTABLE, PROTECTIVE, migration_bodies

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]
ROW, BEFORE, DELETE, UPDATE = 1, 2, 8, 16
CITED = (
    ("tests/payments/test_manual_settlement_ledger.py::test_an_amendment_appends_a_chain_and_the_head_is_the_effective_receipt", ()),
    ("tests/payments/test_manual_settlement_ledger.py::test_only_an_offline_settled_payment_can_have_its_receipt_amended", ()),
    ("tests/payments/test_billing_review.py::test_raw_refund_amendments_cannot_branch_or_point_at_another_payment", ()),
    ("tests/payments/test_cross_audit_tax_numbering_cx9_wp5.py::test_simultaneous_first_receipts_allocate_two_distinct_gapless_numbers", ()),
    ("tests/payments/test_cross_audit_tax_numbering_cx9_wp5.py::test_tax_snapshot_cannot_be_rewritten_through_model_or_bulk_update", ()),
    ("tests/payments/test_cross_audit_tax_numbering_cx9_wp5.py::test_failed_receipt_transaction_returns_its_number_and_cash_receipt_to_the_pool", ()),
    ("tests/payments/test_cross_audit_refund_decisions_cx9_wp5.py::test_decision_replay_is_exactly_once_and_decline_never_moves_money", ()),
    ("tests/payments/test_cross_audit_ledger_states_cx9_wp5.py::test_terminal_payment_cannot_transition_or_append_receipt", ()),
    ("tests/payments/test_finance_receipt_branches_cx4.py::test_ledger_switch_hides_the_screen_but_core_recording_keeps_exact_rows_for_restoration", ()),
)


def _normal(sql):
    return " ".join(re.sub(r"--[^\n]*", "", sql).split())


def _live_guards():
    with connection.cursor() as cursor:
        cursor.execute("""SELECT c.relname, t.tgname, t.tgtype, t.tgenabled, p.proname, p.prosrc,
                                 pg_get_triggerdef(t.oid)
                          FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
                          JOIN pg_proc p ON p.oid = t.tgfoid
                          JOIN pg_namespace n ON n.oid = c.relnamespace
                          WHERE NOT t.tgisinternal AND n.nspname = current_schema()""")
        rows = cursor.fetchall()
    guards, bodies = {}, migration_bodies()
    live = {(table, name): (kind, enabled, function, body, definition)
            for table, name, kind, enabled, function, body, definition in rows}
    reviewed = {(table, name) for table, triggers in PROTECTIVE.items() for name, _fn, _events in triggers}
    for table, name, kind, _enabled, _function, body, _definition in rows:
        if table.startswith("payments_") and kind & ROW and kind & BEFORE and kind & (UPDATE | DELETE):
            # Scope-only triggers have RAISE too. New apparent history protection
            # must be reviewed, never automatically counted as immutable.
            if re.search(r"RAISE EXCEPTION[^;]*(?:immutable|append.only|whole tenant purge|permanent)", body, re.I):
                assert (table, name) in reviewed, (table, name, "unreviewed protective trigger")
    for table, triggers in PROTECTIVE.items():
        for name, function, protected in triggers:
            assert (table, name) in live, (table, name, "missing protective trigger")
            kind, enabled, actual_function, body, definition = live[table, name]
            assert enabled == "O", (table, name, "disabled or replica-only trigger", enabled)
            assert kind & ROW and kind & BEFORE, (table, name, definition)
            assert actual_function == function
            assert _normal(body) == _normal(bodies[function]), (table, name, "protective function changed")
            assert "RAISE EXCEPTION" in bodies[function]
            assert "WHEN (" not in definition, (table, name, "conditional trigger no longer guards all rows")
            if name == "payments_programme_generation_immutable":
                assert "BEFORE UPDATE OF programme_generation ON " in definition
            actual = ({"update"} if kind & UPDATE else set()) | ({"delete"} if kind & DELETE else set())
            # PriceDiscount permits UPDATE explicitly (0034); its trigger still listens to it.
            declared = {"update", "delete"} if table == "payments_pricediscount" else set(protected)
            assert actual == declared, (table, name, actual, declared)
            guards.setdefault(table, set()).update(protected)
    return {table: frozenset(events) for table, events in guards.items() if events}


def test_every_payments_table_is_classified_against_the_live_trigger_catalog():
    tables = {m._meta.db_table for m in apps.get_app_config("payments").get_models()
              if m._meta.managed and not m._meta.proxy}
    live = _live_guards()
    observed = {table: live.get(table, frozenset()) for table in tables}
    unclassified = {t: sorted(observed[t]) for t in sorted(tables ^ (set(GUARDED) | set(MUTABLE))) if t in observed}
    assert tables == set(GUARDED) | set(MUTABLE), "UNCLASSIFIED " + json.dumps(unclassified, sort_keys=True)
    assert not set(GUARDED) & set(MUTABLE)
    assert set(PROTECTIVE) == set(GUARDED)
    assert all(reason.strip() for reason in MUTABLE.values())
    assert {t: e for t, e in observed.items() if t in GUARDED} == GUARDED
    assert {t: e for t, e in observed.items() if t in MUTABLE and e} == {}, "a mutable table gained a guard: reclassify"
    for citation, oracles in CITED:
        assert_cited(citation, *oracles)


def _settled_receipt():
    from apps.payments.models import ManualSettlement
    from tests.payments.test_manual_settlement_ledger import _settled
    _space, _manager, payment = _settled("recon-ledger-guard")
    return ManualSettlement.objects.get(payment=payment)


@pytest.mark.parametrize("statement", ["UPDATE {table} SET reference = 'rewritten' WHERE id = %s",
                                       "DELETE FROM {table} WHERE id = %s"], ids=["update", "delete"])
def test_a_settlement_receipt_cannot_be_rewritten_or_removed_by_raw_sql(statement):
    from apps.payments.models import ManualSettlement
    receipt = _settled_receipt()
    before = list(ManualSettlement.objects.filter(pk=receipt.pk).values())
    table = connection.ops.quote_name(ManualSettlement._meta.db_table)
    with pytest.raises(DatabaseError) as failure, transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(statement.format(table=table), [receipt.pk])
    assert (getattr(failure.value.__cause__, "sqlstate", None)
            or getattr(failure.value.__cause__, "pgcode", None)) == "P0001"
    assert list(ManualSettlement.objects.filter(pk=receipt.pk).values()) == before


@pytest.mark.parametrize("enabled,body,kind", [
    ("D", "BEGIN RAISE EXCEPTION 'immutable'; END;", ROW | BEFORE | UPDATE | DELETE),
    ("R", "BEGIN RAISE EXCEPTION 'immutable'; END;", ROW | BEFORE | UPDATE | DELETE),
    ("O", "BEGIN RETURN NEW; END;", ROW | BEFORE | UPDATE | DELETE),
    ("O", "BEGIN IF FALSE THEN RAISE EXCEPTION 'immutable'; END IF; RETURN NEW; END;", ROW | BEFORE | UPDATE | DELETE),
    ("O", "BEGIN RAISE EXCEPTION 'immutable'; END;", ROW | UPDATE | DELETE),
])
def test_disabled_or_nonprotective_catalogue_entries_never_certify_a_guard(monkeypatch, enabled, body, kind):
    from contextlib import contextmanager
    from types import SimpleNamespace
    import sys
    module = sys.modules[__name__]
    expected = "BEGIN RAISE EXCEPTION 'immutable'; END;"
    monkeypatch.setattr(module, "PROTECTIVE", {"payments_manualsettlement": (("guard", "fn", frozenset({"update", "delete"})),)})
    monkeypatch.setattr(module, "migration_bodies", lambda: {"fn": expected})
    @contextmanager
    def cursor():
        yield SimpleNamespace(execute=lambda *_args: None, fetchall=lambda: [
            ("payments_manualsettlement", "guard", kind, enabled, "fn", body, "CREATE TRIGGER guard BEFORE UPDATE OR DELETE")])
    # The autouse Axes teardown still needs Django's real DB cursor. Its fixture
    # unwinds before pytest's monkeypatch fixture, so keep this patch local.
    with monkeypatch.context() as patch:
        patch.setattr(connection, "cursor", cursor)
        with pytest.raises(AssertionError):
            _live_guards()

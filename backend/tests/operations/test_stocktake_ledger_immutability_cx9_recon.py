"""CX9 C6 cell 91 (stocktake): ledger immutability, blind projection on every surface, apply after void.

* Ledger population (drift-guarded): every operations model whose rows record a stock movement
  (``LEDGER_MODELS``) and every source site that UPDATEs/DELETEs them (``WRITE_PATHS``).
  A raw UPDATE or DELETE of a recorded ledger row must be refused by the database with SQLSTATE
  P0001 and leave the row identical. No trigger or guard exists today: pinned CENSUS-D14-1.
* Blind projection (drift-guarded): every apps file that reads ``expected_quantity`` /
  ``variance_quantity`` is classified; the HTTP surfaces a counter uses (count response, detail,
  list) never project the expected or variance quantity of a blind session while it is counted.
* Apply after void/any non-approved state: cited exact proof.
"""
import ast
from pathlib import Path

import pytest
from django.db import connection, transaction
from django.db.utils import DatabaseError
from django.urls import reverse

from apps.operations.models import InventoryAdjustment, StocktakeLedgerEntry, StocktakeLine
from tests.census.cited_proofs_cx9_recon import assert_cited
from tests.modules.switch_matrix_object_helpers import object_world, response_pair
from tests.operations.route_support_cx11b_g4 import send

pytestmark = [pytest.mark.django_db, pytest.mark.area_stocktake, pytest.mark.area_inventory]
APPS = Path(__file__).resolve().parents[2] / "apps"
LEDGER_MODELS = ("InventoryAdjustment", "StocktakeLedgerEntry")
# file -> why it may UPDATE/DELETE ledger rows (decided paths only).
WRITE_PATHS = {
    "makerspaces/lifecycle_purge_graph.py": "Superadmin tenant purge deletes the whole tenant (purge invariants).",
}
# file -> how it treats a blind, still-counted session.
PROJECTIONS = {
    "operations/serializers_stocktake.py": "StocktakeLineSerializer nulls expected/variance while blind and draft/counting.",
    "operations/admin.py": "Superuser-only control inline (SuperuserOnlyModelAdmin); not a counter surface.",
    "operations/reports_ab_movements.py": "stocktake-variance report reads completed/approved/applied sessions only.",
    "operations/reports_inventory_control.py": "Status-level variance totals for report viewers; no per-line expected value.",
    "operations/org_report_ab.py": "Sorts already-built report rows; no new projection.",
    "operations/report_condition_metrics.py": "Metric name list for report validation; no rows.",
    "operations/report_definitions_ab.py": "Chart spec naming the variance column; no rows.",
    "operations/services_stocktake_helpers.py": "Apply-time comparison; never serialized.",
    "operations/services_stocktake_workflow.py": "Count-time write of expected/variance; response goes through the serializer.",
    "operations/stocktake_discipline.py": "Variance threshold filter for approval; never serialized.",
    "operations/models.py": "Field declarations.",
    "data_export/classification_domain.py": "Tenant export classification of retained columns.",
    "tenant_migration/tenant_dump_field_snapshot_core.py": "Tenant dump field snapshot.",
}
APPLY_AFTER_VOID = ("tests/operations/test_cross_audit_stocktake_cx9_wp1.py::"
                    "test_stocktake_forbidden_state_has_exact_validation_body_and_no_write")


def _files_mentioning(*needles, call=None):
    found = set()
    for path in APPS.rglob("*.py"):
        rel = path.relative_to(APPS).as_posix()
        if "/migrations/" in rel:
            continue
        text = path.read_text(encoding="utf-8")
        if not any(needle in text for needle in needles):
            continue
        if call is None or call(text):
            found.add(rel)
    return found


def _mutates_ledger(text):
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("update", "delete"):
            if any(isinstance(n, ast.Name) and n.id in LEDGER_MODELS for n in ast.walk(node.func.value)):
                return True
    return False


def test_ledger_models_and_their_mutating_paths_are_classified():
    from django.apps import apps as registry
    movement = {m.__name__ for m in registry.get_app_config("operations").get_models()
                if {"delta", "delta_available"} & {f.name for f in m._meta.fields}}
    assert movement == set(LEDGER_MODELS), "A new stock-movement ledger model must be classified here"
    assert _files_mentioning(*LEDGER_MODELS, call=_mutates_ledger) == set(WRITE_PATHS)


def test_every_expected_or_variance_reader_is_classified_for_blind_sessions():
    assert _files_mentioning("expected_quantity", "variance_quantity") - {"machines/service_workflow_actions.py"} == set(PROJECTIONS)
    assert_cited("tests/operations/test_stocktake_states_cx9_wp1r3a.py::"
                 "test_blind_projection_census_covers_every_state_and_every_line_field", "hidden = blind and status")


def test_apply_after_void_or_any_unapproved_state_is_an_exact_refusal():
    assert_cited(APPLY_AFTER_VOID, '"code": "invalid_transition"', "snapshot() == before", "no_domain_writes")


def _ledger_rows():
    space, _, objects = object_world(False)
    from tests.return_helpers import make_product
    product = make_product(space)
    session = objects["stocktake"]
    line = StocktakeLine.objects.create(stocktake=session, product=product, expected_quantity=10,
                                        counted_quantity=8, variance_quantity=-2)
    adjustment = InventoryAdjustment.objects.create(makerspace=space, stocktake=session, product=product,
                                                    delta_available=-2, reason="Stocktake variance")
    entry = StocktakeLedgerEntry.objects.create(makerspace=space, stocktake=session, line=line, product=product,
                                                bucket="available", delta=-2, reason="Stocktake variance")
    return adjustment, entry


def _refused(sql, model, pk):
    before = list(model.objects.filter(pk=pk).values())
    with pytest.raises(DatabaseError) as failure, transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(sql.format(table=connection.ops.quote_name(model._meta.db_table)), [pk])
    assert getattr(failure.value.__cause__, "pgcode", None) == "P0001"
    assert list(model.objects.filter(pk=pk).values()) == before


@pytest.mark.parametrize("statement", ["UPDATE {table} SET reason = 'rewritten' WHERE id = %s",
                                       "DELETE FROM {table} WHERE id = %s"], ids=["update", "delete"])
def test_raw_update_and_delete_of_recorded_stock_ledger_rows_are_refused(statement):
    adjustment, entry = _ledger_rows()
    _refused(statement, InventoryAdjustment, adjustment.pk)
    _refused(statement, StocktakeLedgerEntry, entry.pk)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_blind_counting_session_never_projects_expected_or_variance_over_http(native):
    from tests.return_helpers import make_product
    space, client, objects = object_world(native)
    session = objects["stocktake"]
    session.blind = True
    session.save(update_fields=["blind"])
    product = make_product(space)
    counted = send(client, "POST", reverse("stocktake-count-lines", args=[session.pk]),
                   {"product_id": product.pk, "counted_quantity": 8, "notes": "Shelf A"})
    assert response_pair(counted) == (201, None)
    line = StocktakeLine.objects.get(stocktake=session)
    assert (line.expected_quantity, line.variance_quantity) == (10, -2)  # stored, but never shown while blind
    assert (counted.data["expected_quantity"], counted.data["variance_quantity"], counted.data["counted_quantity"]) == (None, None, 8)
    detail = send(client, "GET", reverse("stocktake-detail", args=[session.pk]))
    assert detail.status_code == 200
    assert [(row["expected_quantity"], row["variance_quantity"]) for row in detail.data["lines"]] == [(None, None)]
    listed = send(client, "GET", reverse("stocktakes", args=[space.pk]))
    rows = listed.data["results"] if isinstance(listed.data, dict) else listed.data
    for row in rows:
        assert all((line_row["expected_quantity"], line_row["variance_quantity"]) == (None, None)
                   for line_row in row.get("lines", ()))

"""Decision 581: classify absence of input/temporal work and assert behavior.

Input-boundary N/A never exempts a clock-driven operation from D04. Non-DRF
docs-root mounts have a literal response contract and no time/input dependence.
Other non-DRF route protocols remain the owning dimension's obligations.
"""
import ast
import inspect
from decimal import Decimal

import pytest
from django.test import RequestFactory

from tests.census.adapters.d04_callables import function_for
from tests.census.exemptions_census_D04 import EXEMPTIONS
from tests.census.inventory_census_D04 import BACKEND, Inventory
from tests.census.quota_cases_census_D04 import CASES as QUOTAS

pytestmark = [pytest.mark.area_platform, pytest.mark.area_api_contract,
              pytest.mark.area_inventory, pytest.mark.area_audit]


@pytest.mark.parametrize("operation", sorted(QUOTAS))
def test_bodyless_clock_operations_retain_time_proofs_and_zero_input(operation):
    # A new optional argument must also fail this zero-input classification.
    assert dict(inspect.signature(function_for(operation)).parameters) == {}
    from tests.census.registry_census_D04 import CASES
    assert CASES[operation] is QUOTAS[operation]
    assert operation not in EXEMPTIONS


@pytest.mark.parametrize("operation", (
    "apps/operations/models_report_schedules.py::validate_schedule_filters",
    "apps/operations/org_report_fg.py::combine_retention",
))
def test_name_only_time_classification_is_pinned_and_asserted(operation):
    path = operation.split("::")[0]
    tree = ast.parse((BACKEND / path).read_text(encoding="utf-8-sig"))
    visitor = Inventory(path, tree)
    visitor.visit(tree)
    actual = next(row for row in visitor.operations if row.key == operation)
    fingerprint, reason = EXEMPTIONS[operation]
    assert (actual.signals, actual.fingerprint) == (("name",), fingerprint)
    assert len(reason.strip()) >= 20


def test_filter_shape_classifier_still_checks_the_real_validator():
    from django.core.exceptions import ValidationError
    from apps.operations.models_report_schedules import validate_schedule_filters

    assert validate_schedule_filters({"from": "2024-02-29"}) is None
    with pytest.raises(ValidationError) as caught:
        validate_schedule_filters([])
    assert caught.value.messages == ["Report filters must be an object."]


def test_cohort_retention_classification_means_weighted_counts_not_time():
    from apps.operations.org_report_fg import combine_retention

    def row(eligible, retained):
        return {"cohort_month": "2024-02", "months_after_join": 1, "cohort_members": eligible,
                "eligible_members": eligible, "retained_members": retained,
                "churned_members": eligible - retained, "reactivated_members": 0}
    rows = [(1, [row(2, 1)]), (2, [row(6, 5)])]
    assert combine_retention(rows, limit=1) == [{**row(8, 6), "retention_percent": Decimal("75.00")}]
    assert combine_retention(rows, limit=0) == []


@pytest.mark.parametrize("method", ("POST", "PUT", "PATCH", "DELETE"))
def test_non_drf_docs_root_writes_have_an_exact_response_and_no_time_contract(method):
    from config.urls import docs_root
    from tests.census.input_inventory_census_D09 import operations

    mounts = [op for op in operations() if op.callback is docs_root and op.method == method]
    assert mounts, "The live docs-root mount must retain its non-DRF classification."
    tree = ast.parse((BACKEND / "config/urls.py").read_text(encoding="utf-8-sig"))
    visitor = Inventory("config/urls.py", tree)
    visitor.visit(tree)
    assert "config/urls.py::docs_root" not in {op.key for op in visitor.operations}
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "docs_root")
    assert [n.id for n in ast.walk(node) if isinstance(n, ast.Name)
            and isinstance(n.ctx, ast.Load) and n.id == "_request"] == []
    expected = b'''<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <title>Space Works API</title>
    <script>
      window.location.replace(window.location.hash ? "/redoc/" : "/docs/");
    </script>
    <noscript>
      <meta http-equiv="refresh" content="0; url=/docs/">
      <a href="/docs/">Open Swagger UI</a>
      <a href="/redoc/">Open Redoc</a>
    </noscript>
  </head>
  <body></body>
</html>'''
    for operation in mounts:
        assert getattr(operation.callback, "cls", None) is None
        response = operation.callback(RequestFactory().generic(method, operation.path))
        assert (response.status_code, response.headers["Content-Type"], response.headers.get("Allow")) == (
            200, "text/html", None)
        assert response.content == expected

"""csv's field limit is process-wide and archive reads raise it, so every reader sets or checks its own."""
import ast
import csv
from pathlib import Path

import pytest
from rest_framework.exceptions import ValidationError

from apps.card_designs import csv_merge
from apps.data_export.archive import configure_portable_csv_reader
from apps.operations.cloud_jobs import admission

APPS = Path(__file__).resolve().parents[1] / "apps"
OWN_LIMIT = {"csv_records", "configure_portable_csv_reader"}


def _name(call):
    function = call.func
    if isinstance(function, ast.Attribute):
        return f"{getattr(function.value, 'id', '')}.{function.attr}"
    return getattr(function, "id", "")


def test_every_csv_reader_sets_or_checks_its_own_limit():
    found, unguarded = 0, []
    for path in APPS.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        functions = [node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
        seen = set()
        for function in [*functions, tree]:  # the module last: only calls outside every function remain
            calls = [node for node in ast.walk(function) if isinstance(node, ast.Call) and node not in seen]
            names = {_name(call) for call in calls}
            readers = [call for call in calls if _name(call) in {"csv.reader", "csv.DictReader"}]
            seen.update(calls)
            found += len(readers)
            if readers and not OWN_LIMIT & names:
                unguarded += [f"{path.relative_to(APPS)}:{call.lineno}" for call in readers]
    assert found >= 8 and not unguarded, unguarded


@pytest.fixture(params=["fresh process", "after an archive read"])
def limit(request):
    before = csv.field_size_limit()
    if request.param == "after an archive read":
        configure_portable_csv_reader()
    yield
    csv.field_size_limit(before)


def test_a_card_merge_refuses_a_long_cell_either_way(limit):
    with pytest.raises(ValidationError) as refused:
        csv_merge.parse("name\n" + "x" * 200_000)
    assert "readable CSV" in str(refused.value.detail)


def test_a_free_profile_archive_with_a_long_field_is_read_either_way(limit, settings, tmp_path):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "free"
    (tmp_path / "rows.csv").write_text("body\n" + "x" * 200_000 + "\n", encoding="utf-8")
    admission.assert_archive(tmp_path)

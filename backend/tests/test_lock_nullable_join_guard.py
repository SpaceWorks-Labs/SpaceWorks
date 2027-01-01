"""No queryset in ``apps`` asks PostgreSQL for a row lock it refuses (see ``tests/lock_join_scan.py``)."""

import ast
import importlib

import pytest
from django.db import DEFAULT_DB_ALIAS, connections
from django.db.models import Q

from tests.lock_join_scan import ROOT, Report, scan

# Keeps the scan from going blind: it compiled 2026 locked querysets when this guard was written.
REACHED_AT_LEAST = 1900


@pytest.fixture(autouse=True)
def compile_without_a_database(monkeypatch):
    default = connections[DEFAULT_DB_ALIAS]
    monkeypatch.setattr(default, "get_autocommit", lambda: False)
    monkeypatch.setitem(vars(default), "pg_version", 160000)


def test_every_row_lock_compiles_to_sql_postgresql_accepts():
    report = Report()
    for source in sorted((ROOT / "apps").rglob("*.py")):
        text = source.read_text(encoding="utf-8-sig")
        if "migrations" in source.parts or "select_for_update" not in text:
            continue
        path = source.relative_to(ROOT).as_posix()
        module = importlib.import_module(path.removesuffix(".py").removesuffix("/__init__").replace("/", "."))
        scan(ast.parse(text), vars(module), path, report)
    assert report.faults == {}, "Lock the row alone: select_for_update(of=(\"self\",)), or drop the join."
    assert len(report.reached) >= REACHED_AT_LEAST, f"{len(report.reached)}: the scan no longer reaches the row locks it used to check."


SAMPLES = {
    # The erasure withdrawal that failed for every member.
    "nullable select_related": 'X.objects.select_for_update().select_related("membership").get(pk=pk)',
    "lock added by a helper": 'locked(X.objects.select_related("membership")).first()',
    "nullable relation in of": 'X.objects.select_for_update(of=("self", "membership")).select_related("membership").first()',
    "of is lost with values_list": 'X.objects.select_for_update(of=("self",)).values_list("membership__user_id").first()',
    "filter through a nullable relation": 'X.objects.select_for_update().filter(membership__user__isnull=True).first()',
    "distinct": 'X.objects.select_for_update(of=("self",)).distinct().first()',
    # The expiry sweep of report exports (F36): the join came from a helper's Q built by ``**``.
    "exclude through a helper's spread lookup": 'X.objects.exclude(unclaimed()).select_for_update().first()',
}


@pytest.mark.parametrize("line", SAMPLES.values(), ids=SAMPLES)
def test_the_scan_sees_each_refused_shape(line):
    assert _faults(line)


@pytest.mark.parametrize("line", [
    'X.objects.select_for_update(of=("self",)).select_related("membership").get(pk=pk)',
    'X.objects.select_for_update().select_related("makerspace").get(pk=pk)',
])
def test_the_scan_accepts_a_lock_on_the_row_alone(line):
    assert not _faults(line)


def locked(rows):
    return rows.select_for_update()


def unclaimed():
    gate = "membership__"
    return Q(**{gate + "user__username__in": ("a", "b")})


def _faults(line):
    from apps.makerspaces.models import MembershipErasureRequest

    report = Report()
    tree = ast.parse(f"def sample(pk):\n    return {line}")
    scan(tree, {"X": MembershipErasureRequest, "Q": Q, "locked": locked, "unclaimed": unclaimed}, "sample.py", report)
    return report.faults

"""Decision 1046: the ``credited`` Beat shape refuses by ALLOW-LIST, proved against synthetic task bodies (no product code, no database).

Every forbidden clock is injected into an otherwise clean orchestrator body and must be refused; the donation ``today`` variable is only accepted when it is the
tenant-local date out of ``_local_candidates`` handed straight to a listed per-row callee.
"""
import ast
import textwrap

import pytest

from tests.census.adapters import d04_credit_guard as guard

CLEAN = "def task():\n    done = 0\n    run_sweep()\n    return done\n"
CLOCKS = ("utcnow", "local_now", "monotonic", "perf_counter", "time_ns", "localtime", "fromtimestamp", "now", "today", "localdate", "to_local", "timedelta", "timezone", "datetime", "date", "time")


def function(source):
    return ast.parse(textwrap.dedent(source)).body[0]


def test_a_clean_orchestrator_body_reads_no_clock():
    assert guard.clock_reads(function(CLEAN)) == set()


@pytest.mark.parametrize("clock", CLOCKS)
@pytest.mark.parametrize("shape", ("name", "attribute", "import_from", "import_module"))
def test_every_forbidden_clock_is_refused_in_every_shape(clock, shape):
    body = {"name": f"    value = {clock}()\n", "attribute": f"    value = holder.{clock}()\n",
            "import_from": f"    from somewhere import {clock}\n", "import_module": f"    import {clock}\n"}[shape]
    assert guard.clock_reads(function(CLEAN.replace("    return done", body + "    return done"))) == {clock}


def test_a_dotted_import_of_a_clock_module_is_refused():
    assert guard.clock_reads(function(CLEAN.replace("    return done", "    from django.utils import timezone\n    return done"))) == {"timezone"}


def test_an_allowed_local_name_is_not_allowed_as_an_attribute():
    source = CLEAN.replace("    return done", "    value = holder.today()\n    return done")
    assert guard.clock_reads(function(source), allow={"today"}) == {"today"}


TODAY = """
def task():
    done = 0
    candidates = _local_candidates("x", finder, 5)
    for row_id, today in bounded.items(candidates):
        done += raise_one(row_id, today)
    return done
"""


def test_today_from_local_candidates_passed_to_a_listed_callee_is_accepted():
    assert guard.today_source_problem(function(TODAY), {"raise_one"}) is None


@pytest.mark.parametrize("edit", (
    ("candidates = _local_candidates(", "candidates = other_source("),
    ("raise_one(row_id, today)", "raise_one(row_id, today + 1)"),
    ("raise_one(row_id, today)", "raise_one(row_id, today.isoformat())"),
    ("raise_one(row_id, today)", "unlisted(row_id, today)"),
    ("for row_id, today in", "for today, row_id in"),
    ("done += raise_one(row_id, today)", "today = utc_day()\n        done += raise_one(row_id, today)"),
))
def test_today_from_anywhere_else_is_refused(edit):
    assert guard.today_source_problem(function(TODAY.replace(*edit)), {"raise_one"}) is not None

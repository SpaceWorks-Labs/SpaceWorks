"""Positive and adversarial source cases for adapters/d03_closure.py (CENSUS-D03-CLOSE). Static only."""
import ast
from textwrap import dedent

import pytest

from tests.census.adapters.d03_closure import closure_certificate
from tests.census.source_census_D03 import Writes

PATH = "apps/example/service.py"


def sites(source):
    tree = ast.parse(dedent(source))
    visitor = Writes(PATH, tree, {"count", "state"})
    visitor.visit(tree)
    return visitor.sites


@pytest.mark.parametrize("source, kind, expected", [
    ("def f():\n    Audit.objects.create(note='x')", "create", "fresh_row_insert"),
    ("def f():\n    Audit.objects.create(note='x')\n    return Other.objects.filter(a=1).count() and 0", "create", None),
    ("def f(e):\n    if e.capacity:\n        Audit.objects.create(note='x')", "create", None),
    ("def f():\n    if Audit.objects.filter(a=1).exists():\n        return\n    Audit.objects.create(note='x')", "create", None),
    ("def f():\n    d = {}\n    d.update(count=1)", "update", "in_memory_update"),
    ("def f(d):\n    d.update(count=1)", "update", None),
    ("def f():\n    d = {}\n    d = Thing.objects.get()\n    d.update(count=1)", "update", None),
    ("def f(c):\n    c.execute('GRANT SELECT ON t TO r')", "execute", "sql_catalog_ddl"),
    # Owner decision 905: SELECT ... FOR UPDATE yields no site at all (test_proof_census_D03 pins that), so the read-only-select
    # certificate is proven on a SELECT whose literal text carries a write keyword the enumerator matches.
    ("def f(c):\n    c.execute(\"SELECT 1 FROM t WHERE note = 'copy'\")", "execute", "sql_read_only_select"),
    ("def f(c):\n    c.execute('SELECT 1; DELETE FROM t')", "execute", None),
    ("def f(c, sql):\n    c.execute(sql)", "execute", None),
    ("def f(c):\n    c.execute('INSERT INTO t VALUES (1) ON CONFLICT DO NOTHING')", "execute", None),
    ("def f(c):\n    c.execute('UPDATE t SET count = count + 1')", "execute", None),
])
def test_closure_certificate_is_issued_only_when_its_premise_holds(source, kind, expected):
    site = next(s for s in sites(source) if s.kind == kind)
    assert closure_certificate(site) == expected


@pytest.mark.parametrize("source, expected", [
    ("@transaction.atomic\ndef f(pk):\n    row = Thing.objects.select_for_update().get(pk=pk)\n    row.save()", "locked_row_in_transaction"),
    ("@transaction.atomic\ndef f(pk):\n    row, _ = Thing.objects.select_for_update().get_or_create(pk=pk)\n    row.save()", "locked_row_in_transaction"),
    ("def f(pk):\n    row = Thing.objects.get(pk=pk)\n    row.save()", None),
    ("def f(pk):\n    row = Thing.objects.select_for_update().get(pk=pk)\n    row.save()", None),
    ("def f(pk):\n    with transaction.atomic():\n        row = Thing.objects.select_for_update().get(pk=pk)\n    row.save()", None),
    ("def f(pk):\n    row = Thing.objects.select_for_update().get(pk=pk)\n    row = stale\n    row.save()", None),
    ("def f(pk):\n    row = Thing.objects.select_for_update().get(pk=pk)\n    transaction.rollback()\n    row.save()", None),
    ("@transaction.atomic\ndef f(pk):\n    for row in Thing.objects.select_for_update().filter(a=1):\n        row.save()", "locked_row_in_transaction"),
    ("def f(pk):\n    for row in Thing.objects.filter(a=1):\n        row.save()", None),
    ("class M:\n    def save(self, *a, **k):\n        super().save(*a, **k)", "model_save_delegate"),
    ("class M:\n    def save(self, *a, **k):\n        if Other.objects.filter(a=1).exists():\n            raise ValueError\n        super().save(*a, **k)", None),
])
def test_round2_certificate_is_issued_only_when_its_premise_holds(source, expected):
    from tests.census.adapters.d03_round2 import round2_certificate
    site = next(s for s in sites(source) if s.kind == "save")
    assert round2_certificate(site) == expected


CURRENT_IF = ("def current(o, *, lock=False):\n    rows = Thing.objects\n    if lock:\n        rows = rows.select_for_update()\n"
              "    return rows.filter(o=o).first()\n")
CURRENT_EXPR = ("def current(o, *, lock=False):\n    rows = Thing.objects.select_for_update() if lock else Thing.objects\n"
                "    return rows.filter(o=o).first()\n")


@pytest.mark.parametrize("source, expected", [
    (CURRENT_IF + "@transaction.atomic\ndef f(o):\n    row = current(o, lock=True)\n    row.save()", "locked_row_in_transaction"),
    (CURRENT_EXPR + "@transaction.atomic\ndef f(o):\n    row = current(o, lock=True)\n    row.save()", "locked_row_in_transaction"),
    (CURRENT_IF + "def f(o):\n    row = current(o)\n    row.save()", None),
    (CURRENT_IF + "def f(o):\n    row = current(o, lock=False)\n    row.save()", None),
    (CURRENT_IF + "def f(o, flag):\n    row = current(o, lock=flag)\n    row.save()", None),
    (CURRENT_IF.replace("rows.filter(o=o).first()", "rows.filter(o=o).values('a').first()")
        + "def f(o):\n    row = current(o, lock=True)\n    row.save()", None),
    ("def current(o, *, lock=False):\n    rows = Thing.objects\n    if lock:\n        rows = rows.select_for_update()\n"
     "    if o:\n        return None\n    return rows.first()\ndef f(o):\n    row = current(o, lock=True)\n    row.save()", None),
    ("def current(o, *, lock=False):\n    rows = Thing.objects\n    if lock:\n        rows = rows.select_for_update()\n"
     "    return rows.filter(o=o).first()\ndef f(o):\n    row = current(o, lock=True)\n    row = stale\n    row.save()", None),
    ("@transaction.atomic\ndef f(qs, o):\n    row = qs.select_for_update().filter(o=o).order_by('-id').first()\n    row.save()", "locked_row_in_transaction"),
    ("def f(qs, o):\n    row = qs.filter(o=o).first()\n    row.save()", None),
    ("def f(o):\n    row = Thing.objects.using('other').select_for_update().filter(o=o).first()\n    row.save()", None),
    ("def f(qs, o):\n    row = qs.select_for_update(of=('other',)).filter(o=o).first()\n    row.save()", None),
    ("def f(qs, o):\n    row = qs.select_for_update().values('a').first()\n    row.save()", None),
    ("def f(o):\n    qs = Thing.objects.using('r')\n    row = qs.select_for_update().filter(o=o).first()\n    row.save()", None),
    ("@transaction.atomic\ndef f(o):\n    qs = Thing.objects.all()\n    row = qs.select_for_update().filter(o=o).first()\n    row.save()", "locked_row_in_transaction"),
])
def test_lock_switch_helper_is_trusted_only_for_a_literal_true_switch(source, expected):
    from tests.census.adapters.d03_round2 import round2_certificate
    site = next(s for s in sites(source) if s.kind == "save" and s.owner.name == "f")
    assert round2_certificate(site) == expected


@pytest.mark.parametrize("source, expected", [
    ("def f(row):\n    return row.x", False),
    ("def f(row):\n    return getattr(row, 'x')", False),
    ("def f(row):\n    return getattr(self.row, name)", False),
    ("from . import mod\ndef f(name):\n    return getattr(mod, name)", True),
    ("def f(name):\n    return getattr(get_module(), name)", True),
    ("from importlib import import_module\ndef f(name):\n    return import_module(name)", True),
    ("import sys\ndef f(name):\n    return sys.modules[name]", True),
])
def test_only_files_that_turn_strings_into_repo_functions_keep_their_string_constants_loose(source, expected):
    from tests.census.adapters.d03_callgraph import reflects
    assert reflects(ast.parse(source)) is expected

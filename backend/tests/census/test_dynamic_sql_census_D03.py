"""Every execute() whose SQL text is not a literal is classified from current source.

Derivation first (adapters/d03_dynamic_sql.py); the residue needs a fingerprinted reviewed row.
A changed function re-opens its row. Classifying a site as safe text never certifies concurrency.
"""
import ast

import pytest

from tests.areas import owners_for_app
from tests.census.adapters.d03_dynamic_sql import classify
from tests.census.dynamic_sql_reviews_census_D03 import REASONS, REVIEWED
from tests.census.source_census_D03 import Writes, census

TREES, _DECLARATIONS, SITES = census()
DYNAMIC = [s for s in SITES if s.kind in {"execute", "executemany"} and "<dynamic-sql>" in s.fields]
DERIVED = {"no_sql_argument", "non_sql_callable", "wrapper_passthrough", "constant_template",
           "allow_listed_identifiers", "psycopg_composed"}


def parameters():
    for site in DYNAMIC:
        marks = [getattr(pytest.mark, f"area_{area}") for area in owners_for_app(site.path.split("/")[1])]
        yield pytest.param(site, id=site.key, marks=marks)


@pytest.mark.parametrize("site", parameters())
def test_dynamic_sql_site_is_classified(site):
    category, _parameterised = classify(site, TREES[site.path])
    if category in DERIVED:
        assert site.key not in REVIEWED, "Derivation now covers this site; delete its reviewed row."
        return
    assert category == "unreviewed"
    fingerprint, reviewed = REVIEWED[site.key]
    assert fingerprint == site.fingerprint, "Re-review this function before accepting the new fingerprint."
    assert reviewed in REASONS


def test_reviewed_rows_have_no_retired_sites():
    assert set(REVIEWED) <= {site.key for site in DYNAMIC}


def sites_of(source):
    tree = ast.parse(source)
    visitor = Writes("apps/demo/x.py", tree, {"status"})
    visitor.visit(tree)
    return tree, [s for s in visitor.sites if "<dynamic-sql>" in s.fields]


@pytest.mark.parametrize("source, expected", [
    ("def f(cursor, table):\n    cursor.execute(f'DELETE FROM {table}')\n", "unreviewed"),
    ("def f(cursor, table):\n    q = cursor.db.ops.quote_name\n    cursor.execute(f'DELETE FROM {q(table)}')\n",
     "allow_listed_identifiers"),
    ("from urllib.parse import quote\ndef f(cursor, table):\n    cursor.execute(f'DELETE FROM {quote(table)}')\n",
     "unreviewed"),
    ("def f(cursor, quote, table):\n    cursor.execute(f'DELETE FROM {quote(table)}')\n", "unreviewed"),
    ("T = 'demo_table'\ndef f(cursor):\n    cursor.execute(f'DELETE FROM {T}')\n", "allow_listed_identifiers"),
    ("def f(cursor, table):\n    cursor.execute('DELETE FROM ' + table)\n", "unreviewed"),
    ("from psycopg import sql\ndef f(cursor, role):\n    cursor.execute(sql.SQL('DROP ROLE {}').format(role))\n",
     "psycopg_composed"),
    ("from psycopg import sql\ndef f(cursor, text):\n    cursor.execute(sql.SQL(text).format())\n", "unreviewed"),
    ("def _run(cursor, sql):\n    cursor.execute(sql)\ndef f(cursor):\n    _run(cursor, 'SELECT 1')\n"
     "def g(cursor, name):\n    _run(cursor, f'DROP {name}')\n", "unreviewed"),
    ("def _run(cursor, sql):\n    cursor.execute(sql)\ndef f(cursor):\n    _run(cursor, 'DELETE FROM t')\n",
     "allow_listed_identifiers"),
    ("def f(pipe):\n    pipe.execute()\n", "no_sql_argument"),
    ("class V:\n    def post(self, request):\n        return self.execute(request)\n", "non_sql_callable"),
])
def test_classifier_regressions(source, expected):
    tree, sites = sites_of(source)
    assert sites
    assert {classify(site, tree)[0] for site in sites} <= {expected}, source

"""Every route name in the unit-scope-wider-4 and wider-6 tests exists (wider-4 round 2 F1).

Those tests need PostgreSQL, so a misspelt name or a forgotten namespace would only show in the last database run.
This reads their source and asks Django for each name. No database.
"""
import ast
from pathlib import Path

import pytest
from django.urls import get_resolver

TESTS = Path(__file__).resolve().parents[1]
FILES = (
    "admin_api/test_unit_scope_3_prices.py",
    "admin_api/test_unit_scope_4_settings.py",
    "bookings/test_broadcast_unit_scope.py",
    "events/test_contributor_access_unit_limit.py",
    "hardware_requests/test_loan_unit_scope.py",
    "makerspaces/test_resource_grant_unit_limit.py",
    *sorted(f"admin_api/{path.name}" for path in TESTS.glob("admin_api/test_unit_scope_6_*.py")),
)
#: What the f-strings in those files are filled with.
FILLED = {"kind": ("booking", "event", "series"), "rows": ("booking", "event"),
          "name": ("list", "approve"),
          "page": ("volunteer-postings-list", "volunteer-postings-detail", "shifts-list", "shifts-detail",
                   "shift-signup-approve")}


def _names(node):
    if isinstance(node, ast.Constant):
        return [node.value]
    names = [""]
    for part in node.values:
        choices = [part.value] if isinstance(part, ast.Constant) else FILLED[part.value.id]
        names = [name + choice for name in names for choice in choices]
    return names


def _asked(source):
    """The first argument of each `reverse(...)` and `world.url(...)`."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call) and node.args and (
                getattr(node.func, "id", "") == "reverse" or getattr(node.func, "attr", "") == "url"
                and getattr(node.func.value, "id", "") == "world"):
            yield from _names(node.args[0])


def _exists(name):
    resolver = get_resolver()
    *spaces, last = name.split(":")
    for space in spaces:
        if space not in resolver.namespace_dict:
            return False
        resolver = resolver.namespace_dict[space][1]
    return last in resolver.reverse_dict


@pytest.mark.parametrize("path", FILES)
def test_every_route_name_exists(path):
    source = (TESTS / path).read_text(encoding="utf-8")
    names = set(_asked(source))
    assert names
    assert not sorted(name for name in names if not _exists(name))


def test_a_name_without_its_namespace_is_noticed():
    assert _exists("evidence_admin:evidence-detail") and not _exists("evidence-detail")

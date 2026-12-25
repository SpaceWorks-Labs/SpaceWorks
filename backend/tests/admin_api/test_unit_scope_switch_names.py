"""Every switch that the unit-scope tests turn on exists and really is on afterwards (unit-scope-wider-6 round 2 F1).

Those tests need PostgreSQL, so a misspelt key, or one whose own requirement stays off, would only show in the last
database run. No database here.
"""
import ast
import importlib
from pathlib import Path

import pytest

from apps.makerspaces.capability_definitions import FEATURES
from apps.makerspaces.capability_eligibility import configuration_feature_enabled
from apps.makerspaces.models import Makerspace
from apps.makerspaces.module_aliases import canonical_module_key
from apps.makerspaces.module_registry import MODULE_KEYS
from tests.admin_api import test_member_scope_b15, unit_scope_3_support

TESTS = Path(__file__).resolve().parents[1]
FILES = sorted(path.relative_to(TESTS).as_posix() for path in TESTS.rglob("test_*.py")
               if "unit_scope_3_support import" in path.read_text(encoding="utf-8"))


def _off(features, modules):
    """The keys among these that would not be on in the space `three` makes with them."""
    space = Makerspace()
    space.enabled_modules = [*space.enabled_modules, "membership", *modules]
    world = [f"membership.{key}" for key in test_member_scope_b15.FEATURES]
    space.enabled_features = [*space.enabled_features, *world, *features]
    return [key for key in modules if canonical_module_key(key) not in MODULE_KEYS] + [
        key for key in features if not configuration_feature_enabled(space, key)]


@pytest.mark.parametrize("path", FILES)
def test_the_switches_of_a_unit_scope_test_are_on(path):
    module, asked = importlib.import_module("tests." + path[:-3].replace("/", ".")), []
    if getattr(module, "three", unit_scope_3_support.three) is not unit_scope_3_support.three:
        return  # its own helper of that name
    names = {**vars(module), "slug": "x", "three": lambda slug, *features, modules=(): asked.append((features, modules))}
    for node in ast.walk(ast.parse((TESTS / path).read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "three":
            eval(compile(ast.Expression(node), path, "eval"), names)
    assert not [key for features, modules in asked for key in _off(features, modules)]


def test_a_wrong_key_and_a_missing_requirement_are_noticed():
    assert _off(("inventory.to_buy", "inventory.repairs"), ("procurements",)) == [
        "procurements", "inventory.to_buy", "inventory.repairs"]
    assert not _off(("inventory.maintenance", "inventory.repairs", "inventory.tobuy"), ("machines",))


def _named(tree):
    """(attribute, key) for each key written into `<space>.enabled_features` or `.enabled_modules`."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Attribute) \
                and node.targets[0].attr in ("enabled_features", "enabled_modules"):
            for part in ast.walk(node.value):
                if isinstance(part, ast.Constant) and isinstance(part.value, str):
                    yield node.targets[0].attr, part.value


def test_every_key_written_in_the_admin_tests_is_in_the_registry():
    wrong = [(path.name, key) for path in sorted((TESTS / "admin_api").glob("*.py"))
             for attribute, key in _named(ast.parse(path.read_text(encoding="utf-8-sig")))
             if (key not in FEATURES if attribute == "enabled_features" else canonical_module_key(key) not in MODULE_KEYS)]
    assert not wrong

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


FIELDS = ("enabled_features", "enabled_modules")


def _named(tree):
    """(field, key) for each key in a list, set or tuple written into a space's `enabled_features` or `enabled_modules`,
    or filtered there (`[key for key in ... if key != "events"]`), by an assignment (`=`, `+=`), as an
    argument, or added with `.append`, `.add` or `.extend`."""
    for node in ast.walk(tree):
        written = []
        if isinstance(node, ast.Assign):
            written = [(target.attr, node.value) for target in node.targets if isinstance(target, ast.Attribute)]
        elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Attribute):
            written = [(node.target.attr, node.value)]
        elif isinstance(node, ast.Call):
            written = [(word.arg, word.value) for word in node.keywords]
            if isinstance(node.func, ast.Attribute) and node.func.attr in ("append", "add", "extend"):
                written.append((getattr(node.func.value, "attr", ""), ast.Tuple(elts=node.args)))
        for field, value in written:
            if field in FIELDS:
                for part in ast.walk(value):
                    keys = part.elts if isinstance(part, (ast.List, ast.Set, ast.Tuple)) else [
                        side for test in getattr(part, "ifs", ()) for found in ast.walk(test)
                        if isinstance(found, ast.Compare) for side in (found.left, *found.comparators)]
                    yield from ((field, key.value) for key in keys
                                if isinstance(key, ast.Constant) and isinstance(key.value, str))


def _unknown(source):
    return {key for field, key in _named(ast.parse(source))
            if (key not in FEATURES if field == "enabled_features" else canonical_module_key(key) not in MODULE_KEYS)}


#: Files that store a key nobody knows on purpose, and the keys: a retired module, or one that must survive a change.
ON_PURPOSE = {
    "backup/test_backup_module_retired.py": {"backup", "inventory_core"},
    "bookings/test_models.py": {"another-custom", "custom"},
    "capabilities_behavior.py": {"old_thing"},
    "events/test_models.py": {"another-custom", "custom"},
    "maintenance/test_module_migration.py": {"custom"},
    "makerspaces/test_backend_b06_unit.py": {"legacy_unknown"},
    "makerspaces/test_membership_payment_module.py": {"custom"},
    "makerspaces/test_module_install.py": {"legacy_thing"},
    "makerspaces/test_remove_in_app_updates.py": {"updates"},
    "test_machine_service_models.py": {"custom"},
}


def test_every_switch_written_in_a_test_is_in_the_registry():
    wrong = {}
    for path in sorted(TESTS.rglob("*.py")):
        try:
            source = path.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            continue  # another program's temporary file
        if any(field in source for field in FIELDS) and (keys := _unknown(source)):
            wrong[path.relative_to(TESTS).as_posix()] = keys
    assert wrong == ON_PURPOSE


def test_a_wrong_name_is_noticed_wherever_it_is_written():
    for added in (".append('inventory.to_buy')", ".add('inventory.to_buy')", ".extend(['inventory.to_buy'])", " += ['inventory.to_buy']"):
        assert _unknown(f"space.enabled_features{added}") == {"inventory.to_buy"}, added
    assert _unknown("space.enabled_features = sorted(set(space.enabled_features) | {'inventory.to_buy', 'inventory.tobuy'})\n"
                    "Makerspace(enabled_modules=['printing', 'inventory'])\n"
                    "space.enabled_modules = [key for key in space.enabled_modules if key != 'event']") == {
                        "inventory.to_buy", "inventory", "event"}

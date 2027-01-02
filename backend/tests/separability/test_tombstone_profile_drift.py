"""Check the on-disk profile from the ordinary suite without loading its conftest."""

import ast
from pathlib import Path

from apps.separability.tombstones import SEPARABLE_APPS

TOMBSTONE_TESTS = Path(__file__).resolve().parents[1] / "tombstone"
SHARED_TEST_FILES = {
    # The rail and permanently installed ledger share the pre-split payments test.
    "payments_rail": "test_payments_removed_surfaces.py",
}


def test_profile_declares_every_separable_app():
    path = TOMBSTONE_TESTS / "conftest.py"
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    assignments = [
        node.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "TOMBSTONE_PROFILE_APPS" for target in node.targets)
    ]
    assert len(assignments) == 1, "Declare TOMBSTONE_PROFILE_APPS once in the tombstone conftest"
    call = assignments[0]
    assert (
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Name)
        and call.func.id == "frozenset"
        and len(call.args) == 1
        and isinstance(call.args[0], ast.Set)
        and not call.keywords
    ), "Declare TOMBSTONE_PROFILE_APPS as a frozenset of literal labels"

    profile = ast.literal_eval(call.args[0])
    assert profile == SEPARABLE_APPS, (
        f"Tombstone profile drift: missing {sorted(SEPARABLE_APPS - profile)}, "
        f"extra {sorted(profile - SEPARABLE_APPS)}"
    )


def test_every_separable_app_has_a_removed_surfaces_test():
    assert SHARED_TEST_FILES.keys() <= SEPARABLE_APPS
    filenames = {
        label: SHARED_TEST_FILES.get(label, f"test_{label}_removed_surfaces.py")
        for label in sorted(SEPARABLE_APPS)
    }
    missing = {label: filename for label, filename in filenames.items() if not (TOMBSTONE_TESTS / filename).is_file()}

    assert missing == {}, f"Missing tombstone tests: {missing}"

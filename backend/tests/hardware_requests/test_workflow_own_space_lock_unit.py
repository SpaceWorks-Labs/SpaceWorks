"""Each reviewed handover command takes the space lock itself, as the first step of its own transaction.

The row-locking helper after it locks the space too, so a count or a "some lock ran" check on the SQL cannot tell
whether the command's own lock is still there. The source can, and needs no database.
"""
import ast
import inspect

import pytest

from apps.hardware_requests import handover_workflow, return_workflow

OWN_LOCK = "lock_makerspace(request.makerspace_id, role='write')"
COMMANDS = ((handover_workflow, "assign_box"), (handover_workflow, "issue_request"),
            (handover_workflow, "set_return_due"), (return_workflow, "return_items"))


def _first_steps(source, name):
    """The first statement of every `with transaction.atomic():` block of the function `name`."""
    function = next(node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef) and node.name == name)
    return [ast.unparse(node.body[0]) for node in ast.walk(function) if isinstance(node, ast.With)
            and ast.unparse(node.items[0].context_expr) == "transaction.atomic()"]


@pytest.mark.parametrize("module, name", COMMANDS, ids=[name for _module, name in COMMANDS])
def test_the_command_locks_the_space_before_anything_else(module, name):
    assert _first_steps(inspect.getsource(module), name) == [OWN_LOCK]


@pytest.mark.parametrize("module, name", COMMANDS, ids=[name for _module, name in COMMANDS])
def test_the_check_notices_a_removed_lock(module, name):
    removed = inspect.getsource(module).replace("lock_makerspace(request.makerspace_id, role=\"write\")", "pass")
    assert _first_steps(removed, name) == ["pass"]

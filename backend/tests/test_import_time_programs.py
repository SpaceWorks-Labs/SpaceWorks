"""Collecting a test module must not need a program the test container lacks (git, Docker).

One such call at import stops collection, and the whole part of the run with it. A function that starts a
program while a module is being imported therefore asks ``shutil.which`` for it first, and the module skips.
"""
import ast
from pathlib import Path

TESTS = Path(__file__).resolve().parent
_STARTERS = {"subprocess.run", "subprocess.Popen", "subprocess.call", "subprocess.check_call",
             "subprocess.check_output", "subprocess.getoutput", "subprocess.getstatusoutput", "os.system", "os.popen"}


def _names(node):
    return {ast.unparse(call.func) for call in ast.walk(node) if isinstance(call, ast.Call)}


def _at_import(node):
    """The calls that run while the module is imported: not function bodies, not the ``__main__`` block."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        for part in (*getattr(node, "decorator_list", ()), node.args):
            yield from _at_import(part)
        return
    if isinstance(node, ast.If) and ast.unparse(node.test) == "__name__ == '__main__'":
        return
    if isinstance(node, ast.Call):
        yield node
    for child in ast.iter_child_nodes(node):
        yield from _at_import(child)


def unguarded(source):
    """Lines that can start a program during import without asking whether it is there."""
    tree = ast.parse(source)
    local = {node.name: _names(node) for node in tree.body if isinstance(node, ast.FunctionDef)}
    unsafe = {name for name, calls in local.items() if calls & _STARTERS and "shutil.which" not in calls}
    return [call.lineno for call in _at_import(tree) if ast.unparse(call.func) in _STARTERS | unsafe]


def test_no_test_module_needs_a_missing_program_to_be_collected():
    found = [f"{path.relative_to(TESTS).as_posix()}:{line}"
             for path in sorted(TESTS.rglob("*.py")) if not any(p.startswith(".") for p in path.relative_to(TESTS).parts)
             for line in unguarded(path.read_text(encoding="utf-8-sig"))]
    assert found == [], "ask shutil.which for the program first, and skip without it: " + ", ".join(found)


def test_the_guard_tells_a_guarded_probe_from_a_bare_one():
    bare = "import subprocess\ndef probe():\n    subprocess.run(['git'])\n\nHAS = probe()\n"
    guarded = bare.replace("    subprocess.run", "    shutil.which('git') and subprocess.run")
    assert unguarded(bare) == [5] and unguarded(guarded) == []
    assert unguarded("import subprocess\nif __name__ == '__main__':\n    subprocess.run(['git'])\n") == []
    assert unguarded("import os\nclass A:\n    found = os.system('git')\n") == [3]

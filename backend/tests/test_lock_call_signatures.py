"""Every call of a shared lock function passes arguments the function has.

Unit tests replace these functions with stand-ins that accept anything, so a wrong keyword stays green there and
raises a TypeError in the running app.
"""
import ast
import inspect
from pathlib import Path

from apps.core import lock_order

APPS = Path(__file__).resolve().parents[1] / "apps"
LOCKS = {name: inspect.signature(value) for name, value in vars(lock_order).items()
         if name.startswith("lock_") and inspect.isfunction(value) and value.__module__ == lock_order.__name__}


def _imported(tree):
    """Local name -> lock function, for names and for the module itself, at any depth of the file."""
    names, modules = {}, set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        for alias in node.names:
            if node.module and node.module.endswith("lock_order") and alias.name in LOCKS:
                names[alias.asname or alias.name] = alias.name
            elif alias.name == "lock_order":
                modules.add(alias.asname or alias.name)
    return names, modules


def _problems(source, where):
    if "lock_order" not in source:
        return 0, []
    tree = ast.parse(source)
    names, modules = _imported(tree)
    calls, problems = 0, []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name):
            target = names.get(func.id)
        elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id in modules:
            target = func.attr if func.attr in LOCKS else None
        else:
            target = None
        if target is None:
            continue
        calls += 1
        open_ended = any(isinstance(arg, ast.Starred) for arg in node.args) or any(k.arg is None for k in node.keywords)
        signature = LOCKS[target]
        bind = signature.bind_partial if open_ended else signature.bind
        args = [arg for arg in node.args if not isinstance(arg, ast.Starred)]
        try:
            bind(*args, **{k.arg: k.value for k in node.keywords if k.arg})
        except TypeError as error:
            problems.append(f"{where}:{node.lineno} {target}: {error}")
    return calls, problems


def test_every_lock_call_fits_its_function():
    calls, problems = 0, []
    for path in sorted(APPS.rglob("*.py")):
        found, wrong = _problems(path.read_text(encoding="utf-8"), path.relative_to(APPS).as_posix())
        calls += found
        problems += wrong
    assert calls > 500, "the scan no longer finds the lock calls"
    assert problems == []


def test_a_keyword_the_function_does_not_have_is_found():
    source = ("from apps.core.lock_order import lock_makerspaces as hold\n"
              "hold((1,), role='write')\nhold((1,), role='write', no_key=True)\n")
    calls, problems = _problems(source, "sample.py")
    assert calls == 2
    assert len(problems) == 1 and problems[0].startswith("sample.py:3 lock_makerspaces")

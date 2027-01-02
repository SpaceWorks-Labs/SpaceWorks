"""Every on_commit hook of an events write re-admits, because the write's admission ends first (gh6, no database)."""
import ast
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace

from apps.encryption import events_admission
from apps.events import notice_admission


def _register(monkeypatch, run_admitted):
    """An earlier hook, then one registered by a command; returns both entries and what ran."""
    ran = []

    def outer():
        ran.append("outer")

    def charge():
        ran.append("charge")

    charge.closes_a_rail = True
    connection = SimpleNamespace(run_on_commit=[(set(), outer, False)])
    monkeypatch.setattr(notice_admission.transaction, "get_connection", lambda: connection)
    monkeypatch.setattr(notice_admission, "run_admitted", run_admitted)
    monkeypatch.setattr(events_admission, "strict_active", lambda: True)
    monkeypatch.setattr(events_admission, "effective_grant", lambda: None)  # the boundary cleared it
    monkeypatch.setattr(events_admission, "clear_grant", lambda: ran.append("cleared"))
    with ExitStack() as stack:
        notice_admission.end_admission(stack, "event")
        connection.run_on_commit.append(({"sp"}, charge, True))
    for _savepoints, hook, _robust in connection.run_on_commit:
        hook()
    return connection.run_on_commit, ran


def test_the_commands_hooks_run_under_a_fresh_admission(monkeypatch):
    def run_admitted(event, function):
        admitted.append(event)
        return function()

    admitted = []
    entries, ran = _register(monkeypatch, run_admitted)

    assert (ran, admitted) == (["cleared", "outer", "charge"], ["event"])
    savepoints, hook, robust = entries[1]
    assert (savepoints, robust, hook.__qualname__.endswith("charge"), hook.closes_a_rail) == ({"sp"}, True, True, True)


def test_a_refused_admission_still_runs_the_hook(monkeypatch):
    _entries, ran = _register(monkeypatch, lambda event, function: None)

    assert ran == ["cleared", "outer", "charge"]


def test_each_inner_commands_hooks_keep_their_own_event(monkeypatch):
    connection = SimpleNamespace(run_on_commit=[])
    admitted = []

    def run_admitted(event, function):
        admitted.append(event)
        return function()

    monkeypatch.setattr(notice_admission.transaction, "get_connection", lambda: connection)
    monkeypatch.setattr(notice_admission, "run_admitted", run_admitted)
    monkeypatch.setattr(events_admission, "strict_active", lambda: True)
    monkeypatch.setattr(events_admission, "effective_grant", lambda: None)
    monkeypatch.setattr(events_admission, "clear_grant", lambda: None)
    with ExitStack() as outer:
        notice_admission.end_admission(outer, "first")
        for event in ("first", "second"):
            with ExitStack() as nested:
                notice_admission.cover_commit_hooks(nested, event)
                connection.run_on_commit.append((set(), lambda: None, False))
    for _savepoints, hook, _robust in connection.run_on_commit:
        hook()

    assert admitted == ["first", "second"]


#: The only modules that may end an admission, and they only by calling it on the spot.
MAY_END = ("encryption/events_admission.py", "events/notice_admission.py", "events/services_capabilities.py")
#: notice_admission alone may hand it to a stack: it covers the commit hooks in the same place.
MAY_PASS_ON = ("encryption/events_admission.py", "events/notice_admission.py")


def _ends_an_admission(source, name):
    """Lines that reach ``clear_grant`` in a way this module may not, however it is spelled."""
    tree = ast.parse(source)
    direct = {id(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)}
    deferred = {id(inner) for node in ast.walk(tree) if isinstance(node, ast.Lambda) for inner in ast.walk(node)}
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.alias) and node.name == "clear_grant" and node.asname:
            found.append(node.lineno)
        if getattr(node, "attr", getattr(node, "id", None)) != "clear_grant":
            continue
        on_the_spot = id(node) in direct and id(node) not in deferred
        if not (name in MAY_PASS_ON or name in MAY_END and on_the_spot):
            found.append(node.lineno)
    return found


def test_the_guard_catches_every_spelling():
    spellings = ("stack.callback(clear_grant)", "stack.callback(lambda: clear_grant())",
                 "stack.callback(partial(clear_grant))", "def end():\n    clear_grant()\nstack.callback(end)",
                 "admission.clear_grant()", "from x import clear_grant as done",
                 "try:\n    yield\nfinally:\n    clear_grant()")
    assert [bool(_ends_an_admission(code, "events/new_boundary.py")) for code in spellings] == [True] * 7
    assert not _ends_an_admission("clear_grant()", "events/services_capabilities.py")


def test_only_end_admission_ends_a_commands_admission():
    apps = Path(notice_admission.__file__).resolve().parents[1]
    bare = {}
    for path in apps.rglob("*.py"):
        name = path.relative_to(apps).as_posix()
        source = path.read_text(encoding="utf-8")
        if "clear_grant" in source and (lines := _ends_an_admission(source, name)):
            bare[name] = lines
    assert bare == {}, "end the admission with notice_admission.end_admission, never on your own"

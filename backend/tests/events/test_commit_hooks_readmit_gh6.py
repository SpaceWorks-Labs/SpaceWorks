"""Every on_commit hook of an events write re-admits, because the write's admission ends first (gh6, no database)."""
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


def test_no_boundary_ends_its_admission_without_covering_its_commit_hooks():
    apps = Path(notice_admission.__file__).resolve().parents[1]
    own = Path(notice_admission.__file__).resolve()
    bare = [str(path.relative_to(apps)) for path in apps.rglob("*.py")
            if path.resolve() != own and "callback(clear_grant)" in path.read_text(encoding="utf-8")]
    assert bare == [], "end the admission with notice_admission.end_admission, never with a bare callback"

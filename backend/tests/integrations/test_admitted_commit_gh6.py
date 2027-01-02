"""A notice sent after an events command still has an admission (gh6, no database)."""
from types import SimpleNamespace

from apps.events import notice_admission
from apps.events.models import Event
from apps.integrations import admitted_commit


def _hooks(monkeypatch):
    hooks = []
    monkeypatch.setattr(admitted_commit.transaction, "on_commit", lambda hook, **kwargs: hooks.append(hook))
    return hooks


def test_events_work_re_admits_the_send_after_commit(monkeypatch):
    hooks, ran, event = _hooks(monkeypatch), [], object()
    monkeypatch.setattr(admitted_commit, "strict_active", lambda: True)
    monkeypatch.setattr(admitted_commit, "effective_grant", lambda: SimpleNamespace(events=frozenset({7})))
    monkeypatch.setattr(Event.objects, "filter", lambda pk: SimpleNamespace(first=lambda: event if pk == 7 else None))
    monkeypatch.setattr(notice_admission, "run_admitted", lambda target, send: ran.append((target, send())))

    admitted_commit.on_commit_admitted(lambda: "sent")
    monkeypatch.setattr(admitted_commit, "effective_grant", lambda: None)  # the boundary cleared it
    hooks[0]()

    assert ran == [(event, "sent")]


def test_other_work_and_a_callers_own_wrapper_are_left_alone(monkeypatch):
    hooks, ran = _hooks(monkeypatch), []
    monkeypatch.setattr(admitted_commit, "strict_active", lambda: False)

    admitted_commit.on_commit_admitted(lambda: ran.append("plain"))
    admitted_commit.on_commit_admitted(lambda: ran.append("wrapped"), lambda send: send())
    for hook in hooks:
        hook()

    assert ran == ["plain", "wrapped"]

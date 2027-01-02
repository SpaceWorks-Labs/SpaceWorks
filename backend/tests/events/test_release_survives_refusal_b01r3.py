"""B01 r3 F2: an event-wide promotion refusal never undoes the change that freed a place (no database)."""
import ast
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

from rest_framework.exceptions import ValidationError

import apps.events.models
from apps.events.hackathons import admission_lifecycle as lifecycle, admission_promotion, admission_rsvp


def refuse(ctx, **options):
    raise ValidationError({"registration_audience": ["Enable this event audience feature first."]})


def test_a_cancellation_goes_through_when_the_waiter_cannot_be_offered(monkeypatch):
    app = SimpleNamespace(pk=4, registration_id=9, member_id=2)
    ended = []
    locked_apps = SimpleNamespace(get=lambda **kw: app)
    monkeypatch.setattr(lifecycle, "HackathonApplication", SimpleNamespace(objects=SimpleNamespace(
        filter=lambda **kw: SimpleNamespace(first=lambda: app), select_for_update=lambda: locked_apps)))
    monkeypatch.setattr(apps.events.models, "EventRegistration", SimpleNamespace(objects=SimpleNamespace(
        filter=lambda **kw: SimpleNamespace(exists=lambda: False))))
    monkeypatch.setattr(lifecycle, "context_locked", lambda *a: SimpleNamespace(event=SimpleNamespace(pk=1)))
    monkeypatch.setattr(admission_rsvp, "subject_applications_locked", lambda app: (None, []))
    monkeypatch.setattr(admission_rsvp, "end_group_locked", lambda ctx, rows, state, **kw: ended.append(state))
    monkeypatch.setattr(admission_promotion.transaction, "atomic", nullcontext)
    monkeypatch.setattr(admission_promotion, "promote_locked", refuse)
    registration = SimpleNamespace(refresh_from_db=lambda: None)
    assert lifecycle.cancel_registration_locked(event=SimpleNamespace(pk=1), registration=registration,
                                               actor=None, member_cancel=False, locks=None) is True
    assert ended == ["withdrawn"]


def test_a_freed_seat_change_goes_through_when_promotion_is_refused(monkeypatch):
    monkeypatch.setattr(lifecycle, "context_locked", lambda *a: SimpleNamespace(event=SimpleNamespace(pk=1)))
    monkeypatch.setattr(admission_promotion.transaction, "atomic", nullcontext)
    monkeypatch.setattr(admission_promotion, "promote_locked", refuse)
    assert lifecycle.promote_event_locked(event=None, actor=None, locks=None) == {"offered": 0, "skipped": []}


def test_only_the_waitlist_commands_call_the_raising_promotion():
    """Withdraw, decline, cancel, expiry and seat changes all go through the guarded call."""
    callers = set()
    for path in Path(admission_promotion.__file__).parent.glob("admission_*.py"):
        for function in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
            if isinstance(function, ast.FunctionDef):
                for node in ast.walk(function):
                    if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "promote_locked":
                        callers.add(function.name)
    assert callers == {"promote_after_release", "resume_waitlist"}

"""The quiz CSV export holds the space row before it writes its audit row (no database)."""
from contextlib import nullcontext
from types import SimpleNamespace

from apps.forms_quiz import views_results as views


def test_export_locks_the_space_before_the_audit_row(monkeypatch):
    calls = []
    space = SimpleNamespace(pk=7)
    for name in ("quiz_space", "quiz_row"):
        monkeypatch.setattr(views, name, lambda *a, value=space, **k: value)
    monkeypatch.setattr(views, "require_pii_access", lambda *a: None)
    monkeypatch.setattr(views, "_filtered_attempts", lambda *a: [])
    monkeypatch.setattr(views, "_write_csv", lambda *a: 0)
    monkeypatch.setattr(views, "tenant_write", lambda *a: nullcontext())
    monkeypatch.setattr(views, "lock_makerspaces", lambda ids, **k: calls.append((ids, k["role"])))
    monkeypatch.setattr(views, "record", lambda *a, **k: calls.append("audit"))
    request = SimpleNamespace(user=object(), query_params={})

    views.QuizAttemptExportView().get(request, 7, 3).close()

    assert calls == [((7,), "write"), "audit"]

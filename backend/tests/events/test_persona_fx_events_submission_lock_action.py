"""A staff lock and the deadline lock write one audit action; old staff-lock rows keep a label."""
import ast
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]


def _literal_actions(path):
    tree = ast.parse((BACKEND / path).read_text(encoding="utf-8"))
    return {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
            and n.value.startswith("event.submission_lock")}


def test_staff_and_deadline_locks_write_the_same_action():
    assert "event.submission_locked" in _literal_actions("apps/events/submissions/workflow.py")
    assert _literal_actions("apps/events/submissions/deadlines.py") == {"event.submission_locked"}


def test_the_command_maps_lock_to_the_past_tense_action():
    source = (BACKEND / "apps/events/submissions/workflow.py").read_text(encoding="utf-8")
    assert 'audit_action = "event.submission_locked" if action == "lock" else f"event.submission_{action}"' in source


def test_old_staff_lock_rows_keep_a_readable_label():
    from apps.audit.presentation import action_label
    assert action_label("event.submission_lock") == action_label("event.submission_locked") == "Event submission locked"

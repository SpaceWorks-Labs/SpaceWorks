"""D15: only `notifications/emit.py` creates a staff feed row.

The web app reads only the inbox. A row created anywhere else gets no inbox copy and reaches nobody.
"""
import ast
from pathlib import Path

import pytest

APPS = Path(__file__).resolve().parents[1] / "apps"
ALLOWED = "notifications/emit.py"
WRITES = {"create", "bulk_create", "get_or_create", "update_or_create", "acreate", "abulk_create"}


def writes(source):
    """Line numbers that make a `notifications.Notification` row, however the model was named."""
    tree = ast.parse(source)
    names = {"Notification"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").endswith(("notifications.models", "models")):
            names |= {alias.asname for alias in node.names if alias.name == "Notification" and alias.asname}
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        called = node.func
        if isinstance(called, ast.Name) and called.id in names:
            found.append(node.lineno)
        elif isinstance(called, ast.Attribute) and called.attr in WRITES:
            owner = ast.unparse(called.value)
            model = owner.removesuffix(".objects").removesuffix("._default_manager").split(".")[-1]
            if (model in names and model != owner) or owner.endswith(".notifications"):
                found.append(node.lineno)
    return found


def test_app_code_creates_a_staff_feed_row_only_in_the_emitter():
    offenders = [f"{path.relative_to(APPS).as_posix()}:{line}"
                 for path in APPS.rglob("*.py") if "migrations" not in path.parts
                 for line in writes(path.read_text(encoding="utf-8"))
                 if path.relative_to(APPS).as_posix() != ALLOWED]
    assert offenders == [], "use apps.notifications.emit.emit_notification: " + ", ".join(offenders)
    assert writes((APPS / ALLOWED).read_text(encoding="utf-8"))  # the guard sees the real writer


@pytest.mark.parametrize("source", [
    "Notification.objects.create(title='x')",
    "Notification.objects.bulk_create(rows)",
    "from apps.notifications.models import Notification as Row\nRow.objects.get_or_create(pk=1)",
    "Notification(title='x').save()",
    "models.Notification._default_manager.create()",
    "space.notifications.create(title='x')",
])
def test_the_guard_catches_every_way_of_writing_one(source):
    assert writes(source)


def test_the_guard_leaves_reads_and_other_models_alone():
    assert not writes("Notification.objects.filter(pk=1)\nNotificationEnvelope.objects.create()")

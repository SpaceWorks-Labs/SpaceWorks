"""D15: only `notifications/emit.py` creates a staff feed row.

The web app reads only the inbox. A row created anywhere else gets no inbox copy and reaches nobody.

Not seen by this guard: the model handed to a helper as an argument, taken from a container or a tuple
assignment, saved through a ModelSerializer, or written with raw SQL.
"""
import ast
from pathlib import Path

import pytest

APPS = Path(__file__).resolve().parents[1] / "apps"
ALLOWED = "notifications/emit.py"
WRITES = {"create", "bulk_create", "get_or_create", "update_or_create", "acreate", "abulk_create",
          "aget_or_create", "aupdate_or_create"}


def writes(source):
    """Line numbers that make a `notifications.Notification` row, however the model was reached."""
    tree = ast.parse(source)
    models, managers = {"Notification"}, set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            models |= {a.asname for a in node.names if a.name == "Notification" and a.asname}
    for node in sorted((n for n in ast.walk(tree) if isinstance(n, ast.Assign)), key=lambda n: n.lineno):
        bound = {target.id for target in node.targets if isinstance(target, ast.Name)}
        if _is_model(node.value, models):
            models |= bound
        elif _reaches(node.value, models, managers):
            managers |= bound
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        called = node.func
        if _looked_up(node) or _is_model(called, models):
            found.append(node.lineno)
        elif isinstance(called, ast.Attribute) and called.attr in WRITES:
            if _reaches(called.value, models, managers) or ast.unparse(called.value).endswith(".notifications"):
                found.append(node.lineno)
        elif isinstance(called, ast.Name) and called.id == "getattr" and len(node.args) > 1:
            name = node.args[1]
            written = not isinstance(name, ast.Constant) or name.value in WRITES
            if written and _reaches(node.args[0], models, managers):
                found.append(node.lineno)
    return found


def _looked_up(node):
    """`apps.get_model` naming this model, in either spelling."""
    if not (isinstance(node, ast.Call) and ast.unparse(node.func).endswith("get_model")):
        return False
    words = [str(a.value).lower() for a in node.args if isinstance(a, ast.Constant)]
    return ".".join(words) == "notifications.notification"


def _is_model(node, models):
    return ((isinstance(node, ast.Name) and node.id in models)
            or (isinstance(node, ast.Attribute) and node.attr == "Notification") or _looked_up(node))


def _reaches(node, models, managers):
    """Whether a chain such as ``X.objects.using(a).filter(b)`` starts at the model or one of its managers."""
    while True:
        if _is_model(node, models) or (isinstance(node, ast.Name) and node.id in managers):
            return True
        if isinstance(node, ast.Call):
            node = node.func
        elif isinstance(node, ast.Attribute):
            node = node.value
        else:
            return False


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
    "Row = Notification\nRow.objects.create()",
    "manager = Notification.objects\nmanager.create()",
    "Notification.objects.filter(pk=1).get_or_create(title='x')",
    "Notification.objects.using('default').create()",
    "apps.get_model('notifications', 'Notification').objects.create()",
    "Row = apps.get_model('notifications.Notification')",
    "getattr(Notification.objects, 'create')()",
    "getattr(Notification.objects, verb)(title='x')",
])
def test_the_guard_catches_every_way_of_writing_one(source):
    assert writes(source)


def test_the_guard_leaves_reads_and_other_models_alone():
    assert not writes("Notification.objects.filter(pk=1)\nNotificationEnvelope.objects.create()")
    assert not writes("apps.get_model('notifications', 'NotificationPreference').objects.create()")
    assert not writes("rows = Notification.objects.filter(pk=1)\ngetattr(Notification, 'Level')")

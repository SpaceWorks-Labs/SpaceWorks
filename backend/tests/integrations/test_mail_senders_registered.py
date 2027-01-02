"""Every sender named in the mail log is registered at start: the worker skips a mail of an unknown sender."""
import ast
from importlib import import_module
from pathlib import Path

from apps.integrations.delivery_sources import SOURCES

APPS = Path(__file__).resolve().parents[2] / "apps"


def _named_senders():
    """(file:line, sender) of each ``dispatch_email(source_kind=...)`` whose sender is a constant."""
    for path in sorted(APPS.rglob("*.py")):
        text = path.read_text(encoding="utf-8-sig")
        if "migrations" in path.parts or "dispatch_email" not in text:
            continue
        for call in ast.walk(ast.parse(text)):
            if not isinstance(call, ast.Call) or ast.unparse(call.func).split(".")[-1] != "dispatch_email":
                continue
            for keyword in call.keywords:
                if keyword.arg != "source_kind":
                    continue
                for node in ast.walk(keyword.value):
                    kind = None
                    if isinstance(node, ast.Constant) and isinstance(node.value, str):
                        kind = node.value
                    elif isinstance(node, ast.Name) and node.id.isupper():
                        module = import_module(".".join(path.relative_to(APPS.parent).with_suffix("").parts))
                        kind = getattr(module, node.id)
                    if kind:
                        yield f"{path.relative_to(APPS).as_posix()}:{call.lineno}", kind


def test_every_named_mail_sender_is_registered():
    found = list(_named_senders())
    assert len(found) >= 10
    assert [row for row in found if row[1] not in SOURCES] == []

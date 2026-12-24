"""B04-r2 F1: every event command has a capability row, and only the holder may offer a ticket."""
import ast
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import NotFound

from apps.events import services_preflight, transfers
from apps.events.services_capabilities import COMMAND_CAPABILITIES

APPS = Path(__file__).resolve().parents[2] / "apps"


def _commands():
    """`module.function` for every `@event_write` command and literal `write_boundary(command=...)`."""
    for path in APPS.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if any(re.search(r"(^|\.)event_write\b", ast.unparse(item)) for item in node.decorator_list):
                    yield ".".join(path.relative_to(APPS).with_suffix("").parts[1:]) + "." + node.name
            elif isinstance(node, ast.Call) and ast.unparse(node.func).endswith("write_boundary"):
                for keyword in node.keywords:
                    if keyword.arg == "command" and isinstance(keyword.value, ast.Constant):
                        yield keyword.value.value


def test_every_event_command_is_registered():
    commands = set(_commands())
    assert "transfers.offer_transfer_once" in commands
    assert sorted(commands - set(COMMAND_CAPABILITIES) - {"direct"}) == []


@pytest.mark.parametrize("actor", [None, SimpleNamespace(pk=2)])
def test_only_the_holder_passes_the_offer_preflight(monkeypatch, actor):
    class Target:
        pk = 5
        objects = SimpleNamespace(select_related=lambda *_: SimpleNamespace(get=lambda **_: Target()))

    holder = SimpleNamespace(pk=9, member_id=1)
    monkeypatch.setattr(services_preflight, "get_object_or_404", lambda *args, **kwargs: holder)
    monkeypatch.setattr(services_preflight, "fresh_actor", lambda value: value)
    for command in (transfers.offer_transfer_once, transfers.cancel_transfer):
        with pytest.raises(NotFound):
            services_preflight.preflight(command, {"actor": actor, "registration": holder}, Target())

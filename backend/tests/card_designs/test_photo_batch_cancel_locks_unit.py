"""Cancelling a photo batch deletes its files after the space lock is released (database-free)."""

import ast
from pathlib import Path

APPS = Path(__file__).resolve().parents[2] / "apps"


def _function(path, name):
    tree = ast.parse((APPS / path).read_text(encoding="utf-8"))
    found, = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == name]
    return found


def _calls(node):
    return {getattr(call.func, "attr", getattr(call.func, "id", "")) for call in ast.walk(node) if isinstance(call, ast.Call)}


def test_the_files_go_after_the_locked_block():
    cancel = _function("card_designs/photo_batch.py", "cancel")
    locked, = [node for node in cancel.body if isinstance(node, ast.With)]
    assert {"lock_makerspaces", "update", "record"} <= _calls(locked) and "_drop_objects" not in _calls(locked)
    after = cancel.body[cancel.body.index(locked) + 1:]
    assert any("_drop_objects" in _calls(node) for node in after)


def test_the_view_adds_no_lock_around_it():
    view = _function("card_designs/views_photo_batch.py", "delete")
    assert "cancel" in _calls(view) and not {"atomic", "lock_makerspaces"} & _calls(view)


def test_an_invite_takes_the_space_at_the_strength_its_mail_needs():
    call, = [node for node in ast.walk(_function("id_programmes/invites.py", "_claim_invite"))
             if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "lock_makerspaces"]
    assert {word.arg: ast.literal_eval(word.value) for word in call.keywords} == {
        "role": "write", "serialize": True, "for_pii": True}

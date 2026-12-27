"""After-commit work that a sweep repeats is `robust`: its failure is logged, the answer stays a success, and the
hooks behind it still run. `HEALED` names the hook and what repeats or closes it."""
import ast
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from apps.card_designs import asset_library

APPS = Path(__file__).resolve().parents[1] / "apps"
HEALED = {
    ("integrations/dispatch_outbox.py", "_enqueue(lid)"): "stale_pending.recover",
    ("integrations/services.py", "enqueue_email(locked.pk)"): "stale_pending.recover",
    ("bookings/services_broadcasts.py", "enqueue("): "resume_broadcasts",
    ("events/services_broadcasts.py", "enqueue("): "resume_broadcasts",
    ("events/programme/broadcast_schedule.py", "enqueue("): "resume_broadcasts",
    ("integrations/broadcasts_worker.py", "enqueue(kind, pk)"): "resume_broadcasts",
    ("card_designs/cutouts.py", "dispatch_cutout(row.pk)"): "cutouts.resume_stuck",
    ("card_designs/cutouts.py", "delete_quietly(key)"): "file receipt",
    ("card_designs/cutouts.py", "_release"): "file receipt",
    ("card_designs/photos.py", "_purge_stale_cutout"): "a stale cut-out never prints; the next run replaces it",
    ("card_designs/photos.py", "delete_quietly"): "file receipt",
    ("card_designs/photo_batch.py", "discard_file"): "upload reservation receipt",
    ("card_designs/asset_library.py", "delete_quietly(key)"): "file receipt",
    ("makerspaces/member_card_storage.py", "_purge_stale_cutout"): "as in photos.py",
    ("makerspaces/module_purge.py", "_free_private_storage"): "none; it must not drop the public pictures' hook",
    ("payments/services_refund_decisions.py", "send"): "resume_refund_dispatches",
    ("data_export/services.py", "delete_failed_upload"): "purge of expired exports",
    ("audit/verification_runs.py", "_enqueue(run.pk)"): "closed as timed out",
    ("tenant_migration/selfhost_move.py", "_dispatch("): "selfhost_move_recovery",
}


@pytest.mark.parametrize(("path", "work"), HEALED)
def test_a_repeated_step_never_fails_the_saved_change(path, work):
    hooks = [node for node in ast.walk(ast.parse((APPS / path).read_text(encoding="utf-8")))
             if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "on_commit"
             and work in ast.unparse(node.args[0])]
    assert hooks
    for hook in hooks:
        assert any(word.arg == "robust" and word.value.value is True for word in hook.keywords), hook.lineno


def test_a_deleted_picture_gives_its_storage_back_with_the_row_and_leaves_a_receipt(monkeypatch):
    done, hooks = [], []
    row = SimpleNamespace(object_key="card-assets/7/a", size_bytes=50, ready=True, asset_id="a", kind="image",
                          delete=lambda: done.append("row"))
    rows = MagicMock()
    rows.objects.select_for_update.return_value.filter.return_value.first.return_value = row
    monkeypatch.setattr(asset_library, "CardDesignAsset", rows)
    monkeypatch.setattr(asset_library, "lock_makerspaces", Mock())
    monkeypatch.setattr(asset_library, "_documents_mentioning", lambda *_: [])
    monkeypatch.setattr(asset_library.audit, "record", Mock())
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.assert_write_allowed", Mock())
    monkeypatch.setattr("apps.makerspaces.limits_usage.free_storage", lambda space, size: done.append(("freed", size)))
    monkeypatch.setattr("apps.makerspaces.purge_object_receipts.record_released_files",
                        lambda key: done.append(("receipt", key)))
    monkeypatch.setattr(asset_library, "transaction", SimpleNamespace(
        on_commit=lambda work, robust=False: hooks.append(robust), atomic=nullcontext))

    asset_library.delete_asset.__wrapped__(None, SimpleNamespace(pk=7), "a")

    assert done == ["row", ("freed", 50), ("receipt", "card-assets/7/a")] and hooks == [True]

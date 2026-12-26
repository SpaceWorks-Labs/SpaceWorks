"""A function that deletes stored files asks `held_objects` first, or says why it cannot hit a file that somebody else
still names (servability-r4 F1). A deleted file does not come back.

If this fails for your new function: does anything but its own row name the file, for example after a purge or an import?
Then ask `apps.makerspaces.purge_object_references.held_objects`. If not, write the reason in `file_delete_reasons`.
"""
import ast
import inspect

import pytest

from apps.makerspaces import storage_reservation_uploads
from tests.makerspaces.file_delete_reasons import LOW_LEVEL, NO_QUESTION
from tests.makerspaces.file_delete_scan import AFTER_A_STORE, DELETES, deleting_functions, every_delete


def test_every_delete_asks_or_has_a_reason():
    asks = every_delete()
    silent = {name for name, asked in asks.items() if not asked}
    assert not silent - NO_QUESTION.keys(), "delete stored files without the question or a reason"
    assert not NO_QUESTION.keys() - silent, "do not delete any more, or ask now: remove their reason"
    assert {"backup/space_restore_objects.py::delete_unreferenced",
            "makerspaces/purge_object_receipts.py::_reconcile_one",
            "makerspaces/storage_reservation_uploads.py::cleanup_upload"} <= asks.keys() - silent


def test_the_scan_knows_every_low_level_delete():
    """servability-r4 L3: their reason says that the scan finds whoever calls them."""
    names = {name.rpartition("::")[2].rpartition(".")[2] for name, reason in NO_QUESTION.items() if reason == LOW_LEVEL}
    assert not names - DELETES - AFTER_A_STORE.keys()


def test_the_claim_of_an_upload_asks():
    """`cleanup_upload` only asks again for files that came back."""
    tree = ast.parse(inspect.getsource(storage_reservation_uploads._claim_upload))
    assert "held_objects" in {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}


@pytest.mark.parametrize("body, found", [
    ("delete_all_versions(client, bucket=b, key=k)", {"f": False}),
    ("storage.delete_object(key)", {"f": False}),
    ("transaction.on_commit(lambda: storage.delete_object(key))", {"f": False}),
    ("print_storage.delete(key)", {"f": False}),
    ("transaction.on_commit(lambda: website_assets.release(space, key, size))", {"f": False}),
    ("discard_staging_on_commit(key)", {"f": False}), ("lock.release()", {}),
    ("if key not in held_objects({key}): storage.delete_object(key)", {"f": True}),
    ("from .storage import delete\n    delete(key)", {"f": False}),
    ("row.delete()", {}), ("cache.delete(key)", {}),
])
def test_the_scan_sees_each_way_to_delete(body, found):
    assert deleting_functions(f"def f():\n    {body}\n") == found

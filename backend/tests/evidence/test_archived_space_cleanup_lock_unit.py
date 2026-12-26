"""An archived space still finishes a started photo expiry: every lock on that way admits it (no database)."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from apps.evidence import receipt_recovery
from apps.makerspaces import limits_usage, storage_reservations


@pytest.mark.parametrize("module,act", [
    (receipt_recovery, lambda: receipt_recovery.lock_space(7)),
    (limits_usage, lambda: limits_usage.free_storage(SimpleNamespace(pk=7), 5)),
    (storage_reservations, lambda: storage_reservations.release(SimpleNamespace(pk=7), "evidence/7/a")),
])
def test_the_lock_admits_an_archived_space(monkeypatch, module, act):
    asked = []
    monkeypatch.setattr(module, "lock_makerspace_rows",
                        lambda ids, **options: (asked.append((ids, options)), MagicMock())[1])
    monkeypatch.setattr(limits_usage, "release_storage_locked", lambda *_: None)
    monkeypatch.setattr(storage_reservations, "Reservation", MagicMock())
    if hasattr(module, "transaction"):
        monkeypatch.setattr(module, "transaction", SimpleNamespace(atomic=nullcontext))
    act()
    [(ids, options)] = asked
    assert ids == (7,) and options["role"] == "write" and options["archived_cleanup"] == (7,)

"""Switching a hand-carried import on, and finishing one whose files were cleaned up, without a database (B07-r3 F4)."""
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.tenant_migration import import_retry, selfhost_move_import


@pytest.mark.parametrize("acquired", [True, False])
def test_the_switch_holds_the_run_lock_from_the_check_to_the_end(monkeypatch, acquired):
    held, seen = [], []

    @contextmanager
    def lock(job_id):
        held.append(job_id)
        yield SimpleNamespace(acquired=acquired)
        held.pop()

    monkeypatch.setattr(selfhost_move_import, "import_run_lock", lock)
    monkeypatch.setattr(selfhost_move_import, "_activate_locked", lambda job: seen.append(list(held)))
    if acquired:
        selfhost_move_import._activate(SimpleNamespace(pk="job-1"))
        assert seen == [["job-1"]]
    else:
        with pytest.raises(selfhost_move_import.SelfHostImportError) as busy:
            selfhost_move_import._activate(SimpleNamespace(pk="job-1"))
        assert busy.value.code == "import_running" and seen == []


@pytest.mark.parametrize("status, space, rolled_back, expected", [
    ("completed", "importing", True, True), ("completed", "importing", False, False),
    ("completed", "active", True, False), ("completed", "aborted", True, False),
    ("completed", None, True, False), ("finalizing", "importing", True, False),
])
def test_only_a_waiting_import_that_lost_its_files_gets_them_back(status, space, rolled_back, expected):
    objects = Mock()
    objects.filter.return_value.exists.return_value = rolled_back
    job = SimpleNamespace(status=status, import_objects=objects,
                          target_makerspace=space and SimpleNamespace(lifecycle_state=space))
    assert import_retry._files_cleaned_up(job) is expected

"""A hand-carried import that nobody can finish has a safe way out (backend-B07-r6 F3, decision 2345). No database."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from apps.tenant_migration import aborted_import_purge, offline_stop, target_state
from apps.tenant_migration.selfhost_move_import import SelfHostImportError

Status = offline_stop.Status


class Rows(list):
    select_related = select_for_update = order_by = filter = values_list = lambda self, *_a, **_kw: self

    def first(self):
        return self[0] if self else None

    def get(self, **_kwargs):
        return self[0]

    def exists(self):
        return bool(self)


@pytest.fixture
def stop(monkeypatch):
    """The real function with stubbed rows; `done` is the order of what it changed."""
    done, saved = [], []

    def run(*, status=Status.FAILED, state="importing", offline=True, paired=False, lock=True, confirm="forge", job=True):
        space = state and SimpleNamespace(pk=3, name="Forge", slug="forge", lifecycle_state=state)
        row = SimpleNamespace(pk="job-1", status=status, target_makerspace=space, target_makerspace_id=3, terminal_at=None,
                              run_request={"offline": True} if offline else {}, source_archive_digest="a" * 64,
                              save=lambda update_fields: saved.append(update_fields))
        monkeypatch.setattr(offline_stop.TenantImportJob, "objects", Rows([row] if job else []))
        monkeypatch.setattr(offline_stop.MigrationPairing, "objects", Rows([1] if paired else []))
        monkeypatch.setattr(offline_stop, "import_run_lock", lambda _pk: nullcontext(SimpleNamespace(acquired=lock)))
        monkeypatch.setattr(offline_stop, "lock_makerspace", lambda _pk, role: done.append("space lock") or space)
        offline_stop.stop_offline_import(object(), "job-1", confirm)
        return row

    def moved(_pk, expected, new):
        done.append(f"{expected} to {new}")
        return 1

    monkeypatch.setattr("apps.tenant_migration.services_import_job._require_superadmin", lambda _actor: done.append("superadmin"))
    monkeypatch.setattr(offline_stop, "_abort", offline_stop._abort.__wrapped__)  # without its transaction
    monkeypatch.setattr(offline_stop, "lock_archive", lambda _digest: done.append("archive lock"))
    monkeypatch.setattr(target_state, "transition_target", moved)
    monkeypatch.setattr(offline_stop.audit, "record", lambda _actor, action, **_kw: done.append(action))
    monkeypatch.setattr("apps.tenant_migration.object_import.rollback_import_objects", lambda _job: done.append("files"))
    monkeypatch.setattr("apps.makerspaces.lifecycle_purge.purge", lambda _space, _actor: done.append("purge"))
    return run, done


ALL = ["superadmin", "archive lock", "space lock", "importing to aborted", "tenant_migration.import_stopped", "files", "purge"]


@pytest.mark.parametrize("status", [Status.FAILED, Status.COMPLETED, Status.ABANDONED])
def test_an_import_that_stopped_is_aborted_and_what_it_made_is_deleted(stop, status):
    run, done = stop
    assert run(status=status).status == Status.ABANDONED and done == ALL


def test_a_deletion_that_was_interrupted_goes_on(stop):
    run, done = stop
    run(status=Status.ABANDONED, state="aborted")
    assert done == ["superadmin", "archive lock", "space lock", "files", "purge"]


@pytest.mark.parametrize("case, code", [
    ({"lock": False}, "import_running"), ({"status": Status.FINALIZING}, "import_running"),
    ({"paired": True}, "paired_import"), ({"offline": False}, "paired_import"),
    ({"state": "active"}, "already_live"), ({"state": "suspended"}, "already_live"),
    ({"state": None}, "nothing_to_stop"), ({"job": False}, "not_found"),
    ({"confirm": ""}, "confirm_needed"), ({"confirm": "Forge2"}, "confirm_needed"),
])
def test_everything_else_is_refused_and_nothing_changes(stop, case, code):
    run, done = stop
    with pytest.raises(SelfHostImportError) as refused:
        run(**case)
    assert refused.value.code == code and done == ["superadmin"]


def test_a_space_that_goes_live_in_between_is_not_touched(stop, monkeypatch):
    run, done = stop
    live = SimpleNamespace(pk=3, name="Forge", slug="forge", lifecycle_state="active")
    real = run.__globals__["offline_stop"]._abort

    def late(actor, job):
        monkeypatch.setattr(offline_stop, "lock_makerspace", lambda _pk, role: live)
        real(actor, job)

    monkeypatch.setattr(offline_stop, "_abort", late)
    with pytest.raises(SelfHostImportError, match="switched on"):
        run()
    assert done == ["superadmin", "archive lock"]


@pytest.mark.parametrize("offline, paired, status, allowed", [
    (True, False, Status.ABANDONED, True),
    (True, True, Status.ABANDONED, False),  # an old server waits for the receipt
    (False, False, Status.ABANDONED, False),
    (True, False, Status.COMPLETED, False), (True, False, Status.FAILED, False),  # nobody stopped it here
])
def test_the_purge_needs_no_receipt_only_where_no_old_server_waits(monkeypatch, offline, paired, status, allowed):
    job = SimpleNamespace(pk="job-1", status=status, run_request={"offline": offline})
    monkeypatch.setattr(aborted_import_purge.TenantImportJob, "objects", Rows([job]))
    monkeypatch.setattr(aborted_import_purge.MigrationReceipt, "objects", Rows())
    monkeypatch.setattr(offline_stop.MigrationPairing, "objects", Rows([1] if paired else []))
    with nullcontext() if allowed else pytest.raises(Exception, match="has not ended"):
        aborted_import_purge.require_signed_abort(object())

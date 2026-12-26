"""A hand-carried import that nobody can finish has a safe way out (backend-B07-r6 F3, decision 2345). No database."""
import io
import uuid
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from django.core.management import call_command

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

    def run(*, status=Status.FAILED, state="importing", offline=True, paired=False, lock=True, confirm="forge", copy="file", signed=False,
            job=True):
        space = state and SimpleNamespace(pk=3, name="Forge", slug="forge", lifecycle_state=state)
        row = SimpleNamespace(pk="job-1", status=status, target_makerspace=space, target_makerspace_id=3, terminal_at=None,
                              run_request={"offline": True} if offline else {}, source_archive_digest="a" * 64,
                              save=lambda update_fields: saved.append(update_fields))
        monkeypatch.setattr(offline_stop.TenantImportJob, "objects", Rows([row] if job else []))
        monkeypatch.setattr(offline_stop.MigrationPairing, "objects", Rows([1] if paired else []))
        monkeypatch.setattr(offline_stop.MigrationReceipt, "objects", Rows([1] if signed else []))
        monkeypatch.setattr(offline_stop, "import_run_lock", lambda _pk: nullcontext(SimpleNamespace(acquired=lock)))
        monkeypatch.setattr(offline_stop, "lock_makerspace", lambda _pk, role: done.append("space lock") or space)
        offline_stop.stop_offline_import(object(), "job-1", confirm, copy)
        return row

    def moved(_pk, expected, new):
        done.append(f"{expected} to {new}")
        return 1

    monkeypatch.setattr("apps.tenant_migration.services_import_job._require_superadmin", lambda _actor: done.append("superadmin"))
    monkeypatch.setattr(offline_stop, "_abort", offline_stop._abort.__wrapped__)  # without its transaction
    monkeypatch.setattr(offline_stop, "lock_archive", lambda _digest: done.append("archive lock"))
    monkeypatch.setattr(target_state, "transition_target", moved)
    monkeypatch.setattr(offline_stop.audit, "record", lambda _actor, action, **kw: done.append((action, kw["meta"]["other_copy"])))
    monkeypatch.setattr("apps.tenant_migration.object_import.rollback_import_objects", lambda _job: done.append("files"))
    monkeypatch.setattr("apps.makerspaces.lifecycle_purge.purge", lambda _space, _actor: done.append("purge"))
    return run, done


STOPPED = ("tenant_migration.import_stopped", "file")
ALL = ["superadmin", "archive lock", "space lock", "importing to aborted", STOPPED, "files", "purge"]


@pytest.mark.parametrize("status", [Status.FAILED, Status.COMPLETED, Status.ABANDONED])
def test_an_import_that_stopped_is_aborted_and_what_it_made_is_deleted(stop, status):
    run, done = stop
    assert run(status=status).status == Status.ABANDONED and done == ALL


def test_a_deletion_that_was_interrupted_goes_on(stop, monkeypatch):
    from apps.tenant_migration.management.commands import stop_portable_import

    run, done = stop
    again = ["superadmin", "archive lock", "space lock", STOPPED, "files", "purge"]
    run(status=Status.ABANDONED, state="aborted")
    assert done == again
    done.clear()  # the same rows once more, through the command itself
    monkeypatch.setattr(stop_portable_import.User, "objects", Rows([object()]))
    said = io.StringIO()
    call_command("stop_portable_import", str(uuid.uuid4()), "--actor-id=1", "--confirm=forge", "--other-copy=file", stdout=said)
    assert done == again and "deleted Forge" in said.getvalue()


def test_a_stop_that_was_interrupted_and_then_paired_goes_on_once_the_receipt_is_signed(stop):
    """backend-B07-r7 F3: before the receipt the old server waits, so the screen signs it first."""
    run, done = stop
    with pytest.raises(SelfHostImportError, match="on the screen"):
        run(status=Status.ABANDONED, state="aborted", paired=True)
    assert done == ["superadmin"]
    run(status=Status.ABANDONED, state="aborted", paired=True, signed=True, copy="old-server")
    assert done[-2:] == ["files", "purge"]


@pytest.mark.parametrize("copy, code", [("file", "file_refused"), ("", "confirm_needed")])
def test_after_the_receipt_the_file_is_no_other_copy(stop, copy, code):
    """backend-B07-r8 F3: this server never lets that file in again."""
    run, done = stop
    with pytest.raises(SelfHostImportError, match="same file can") as refused:
        run(status=Status.ABANDONED, state="aborted", paired=True, signed=True, copy=copy)
    assert refused.value.code == code and done == ["superadmin"]
    assert "old server" in str(refused.value) and "--other-copy old-server" in str(refused.value)


def test_storage_that_does_not_answer_leaves_a_stop_that_can_be_repeated(stop, monkeypatch):
    run, done = stop

    def dead(_job):
        raise OSError("storage")

    with monkeypatch.context() as broken:
        broken.setattr("apps.tenant_migration.object_import.rollback_import_objects", dead)
        with pytest.raises(SelfHostImportError, match="stopped, but the space is not deleted yet") as refused:
            run()
    assert refused.value.code == "not_deleted_yet" and "purge" not in done
    run(status=Status.ABANDONED, state="aborted")
    assert done[-2:] == ["files", "purge"]


@pytest.mark.parametrize("copy", ["", "nowhere"])
def test_nothing_is_deleted_until_somebody_says_where_the_other_copy_is(stop, copy):
    """backend-B07-r7 F1: this server cannot see whether the old one still has the space."""
    run, done = stop
    with pytest.raises(SelfHostImportError) as refused:
        run(copy=copy)
    text = str(refused.value)
    assert refused.value.code == "confirm_needed" and done == ["superadmin"]
    assert "may be the only copy" in text and "the old server still has it" in text and "--other-copy" in text


@pytest.mark.parametrize("status, state, signs", [
    (Status.ABANDONED, "aborted", True), (Status.COMPLETED, "aborted", False), (Status.ABANDONED, "active", False)])
def test_the_screen_signs_for_an_import_that_was_stopped_before_it_was_paired(monkeypatch, status, state, signs):
    """The real step behind "stop for good": a space that is already aborted can never go live."""
    from apps.tenant_migration import target_cutover
    from apps.tenant_migration.protocol_errors import TransitionConflictError
    job = SimpleNamespace(status=status, Status=Status)
    receipt = SimpleNamespace(**dict.fromkeys(("migration_id", "receipt_id", "signer_fingerprint", "source_deployment_id",
                                               "target_deployment_id", "format_version"), "x"))
    space = SimpleNamespace(pk=3)
    monkeypatch.setattr(target_cutover, "lock_archive", lambda _digest: None)
    monkeypatch.setattr(target_cutover, "_lock_target_scope", lambda pairing, _job: (pairing, job, space))
    monkeypatch.setattr(target_cutover.MigrationReceipt, "objects", Rows())
    monkeypatch.setattr(target_cutover, "require_no_other_copy", lambda _pairing: None)
    monkeypatch.setattr(target_state, "target_has_state", lambda _pk, wanted: wanted == state)
    monkeypatch.setattr(target_state, "transition_target", lambda *_args: 0)
    monkeypatch.setattr(target_cutover, "issue_local_receipt", lambda *_args: receipt)
    monkeypatch.setattr(target_cutover, "persisted_envelope", lambda row: row)
    monkeypatch.setattr(target_cutover.audit, "record", lambda *_args, **_kw: None)
    sign = target_cutover._abort_target_transaction.__wrapped__
    with nullcontext() if signs else pytest.raises(TransitionConflictError):
        assert sign(pairing=SimpleNamespace(archive_digest="a" * 64), import_job=job, actor=object()) is receipt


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

    def late(actor, job, other_copy):
        monkeypatch.setattr(offline_stop, "lock_makerspace", lambda _pk, role: live)
        real(actor, job, other_copy)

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

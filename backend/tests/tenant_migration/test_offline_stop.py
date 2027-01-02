"""An unfinished hand-carried import is ended, purged, and the space can be imported again (backend-B07-r6 F3)."""
import io

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.accounts import pii_access
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.encryption.services import get_or_create_active_dek
from apps.makerspaces.models import Makerspace
from apps.tenant_migration import selfhost_move as moves
from apps.tenant_migration.models import TenantImportJob
from apps.tenant_migration.models_selfhost_move import SelfHostMoveRequest
from tests.accounts.account_factories import make_staff
from tests.data_export.portable_helpers import make_space
from tests.encryption.conftest import enabled_encryption
from tests.tenant_migration.protocol_helpers import superadmin
from tests.tenant_migration.test_selfhost_move_roundtrip import move_keys  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def test_an_import_that_cannot_be_finished_is_stopped_and_imported_again(move_keys):  # noqa: F811
    with enabled_encryption():
        root = superadmin("cmd-stop-root")
        space = make_space("cmd-stop-source")
        get_or_create_active_dek(space.pk)
        manager = make_staff(space, username="cmd-stop-manager", email="manager@cmd-stop.test", password="travels-1")
        move = moves.request_move(manager, space, "We are going self-hosted.")
        moves.decide(root, move, approve=True)
        pii_access.open_grant(root, space, "Exporting the space for its move")
        moves.start_export(root, move, move_keys["target"][1])
        done = moves.run_export(move.pk, move_keys["target"][1], root.pk,
                                SelfHostMoveRequest.objects.get(pk=move.pk).export_attempt)
        assert done.status == SelfHostMoveRequest.Status.EXPORTED, f"the export failed: {done.failure_code}"
        User.objects.filter(pk=manager.pk).update(email="")  # one database plays both servers

        def bring(slug, *extra):
            call_command("import_portable_tenant_dump", f"--archive={done.artifact_path}", f"--sha256={done.artifact_sha256}",
                         f"--actor-id={root.pk}", f"--slug={slug}", *extra, stdout=io.StringIO())

        bring("cmd-stop-first", "--no-activate")
        first = Makerspace.objects.get(slug="cmd-stop-first")
        job = TenantImportJob.objects.get(target_makerspace=first)
        TenantImportJob.objects.filter(pk=job.pk).update(status="failed")
        person = job.identity_decisions.get(source_user_id=str(manager.pk)).target_user_id
        with pytest.raises(CommandError, match=f"move-space.sh stop {job.pk}"):
            bring("cmd-stop-second")
        with pytest.raises(CommandError, match="confirm_needed.*--confirm cmd-stop-first"):
            call_command("stop_portable_import", str(job.pk), f"--actor-id={root.pk}", stdout=io.StringIO())
        assert Makerspace.objects.filter(pk=first.pk, lifecycle_state="importing").exists()

        call_command("stop_portable_import", str(job.pk), f"--actor-id={root.pk}", "--confirm=cmd-stop-first",
                     "--other-copy=file",
                     stdout=io.StringIO())
        assert not Makerspace.objects.filter(pk=first.pk).exists() and not User.objects.filter(pk=person).exists()
        assert not TenantImportJob.objects.filter(pk=job.pk).exists()
        assert AuditLog.objects.get(action="tenant_migration.import_stopped", actor=root).meta["other_copy"] == "file"

        bring("cmd-stop-second")
        assert Makerspace.objects.get(slug="cmd-stop-second").lifecycle_state == "active"
        live = TenantImportJob.objects.get(target_makerspace__slug="cmd-stop-second")
        with pytest.raises(CommandError, match="already_live"):
            call_command("stop_portable_import", str(live.pk), f"--actor-id={root.pk}", "--confirm=cmd-stop-second",
                         "--other-copy=file",
                         stdout=io.StringIO())


def test_a_stop_that_was_interrupted_and_then_paired_can_still_be_ended(monkeypatch, settings):
    """backend-B07-r7 F3: the old server gets its receipt, and the space goes."""
    from cryptography.fernet import Fernet

    from apps.tenant_migration import cutover
    from apps.tenant_migration.offline_stop import stop_offline_import
    from apps.tenant_migration.selfhost_move_import import SelfHostImportError
    from tests.tenant_migration.protocol_helpers import import_job, target_pairing

    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")
    root = superadmin("stop-then-paired")
    pairing, _source, _key = target_pairing(root)
    job = import_job(pairing, status="failed")
    TenantImportJob.objects.filter(pk=job.pk).update(run_request={"offline": True})
    space = job.target_makerspace

    def stop():
        return stop_offline_import(root, job.pk, space.slug, "old-server")

    def dead(_job):
        raise OSError("storage")

    with monkeypatch.context() as unpaired:
        unpaired.setattr("apps.tenant_migration.offline_stop.is_hand_carried", lambda _job: True)  # not paired yet
        unpaired.setattr("apps.tenant_migration.object_import.rollback_import_objects", dead)
        with pytest.raises(SelfHostImportError, match="not deleted yet"):
            stop()
    space.refresh_from_db()
    assert space.lifecycle_state == "aborted"
    with pytest.raises(SelfHostImportError, match="on the screen"):
        stop()
    receipt = cutover.abort_target(pairing=pairing, import_job=job, actor=root)
    assert receipt["payload"]["operation"] == "target_abort"
    stop()
    assert not Makerspace.objects.filter(pk=space.pk).exists()

"""RECOVER-PLATFORM (decision 1217): `manage.py import_portable_tenant_dump` run end to end, and the fence reopen rerun.

The source and target are the same test database (the target's restore key is the one-shot recipient), as in
`test_selfhost_move_roundtrip.py`; this file drives the COMMAND instead of the service function.
"""
import io
import uuid

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.accounts import pii_access
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.encryption.models import PiiMakerspaceWriteFence
from apps.encryption.services import get_or_create_active_dek
from apps.encryption.write_fence import close_makerspace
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


def test_the_import_command_imports_a_move_archive_and_activates_the_new_space(move_keys):  # noqa: F811
    with enabled_encryption():
        root = superadmin("cmd-import-root")
        space = make_space("cmd-import-source")
        get_or_create_active_dek(space.pk)
        manager = make_staff(space, username="cmd-import-manager", email="manager@cmd-import.test")
        move = moves.request_move(manager, space, "We are going self-hosted.")
        moves.decide(root, move, approve=True)
        pii_access.open_grant(root, space, "Exporting the space for its move")
        moves.start_export(root, move, move_keys["target"][1])
        User.objects.exclude(pk=root.pk).update(email="")  # same database: no email may clash
        done = moves.run_export(move.pk, move_keys["target"][1], root.pk)
        assert done.status == SelfHostMoveRequest.Status.EXPORTED, done.failure_code

        out = io.StringIO()
        call_command("import_portable_tenant_dump", f"--archive={done.artifact_path}",
                     f"--sha256={done.artifact_sha256}", f"--actor-id={root.pk}", "--slug=cmd-import-target", stdout=out)
        assert out.getvalue().strip() == "Imported Cmd-Import-Source as /cmd-import-target (active)." or \
            "as /cmd-import-target (active)." in out.getvalue()
        target = Makerspace.objects.get(slug="cmd-import-target")
        assert target.lifecycle_state == "active"
        job = TenantImportJob.objects.get(target_makerspace=target)
        assert job.source_archive_digest == done.artifact_sha256
        assert AuditLog.objects.filter(action="selfhost_move.imported").count() == 1


def test_reopening_a_fence_twice_is_one_audited_reopen_and_then_the_same_typed_refusal():
    actor = get_user_model().objects.create_superuser(username=f"rcp-fence-{uuid.uuid4().hex[:8]}", is_superuser=True)
    space = Makerspace.objects.create(name="Rcp Fence", slug=f"rcp-fence-{uuid.uuid4().hex[:8]}")
    operation = close_makerspace(space.id, PiiMakerspaceWriteFence.OperationKind.DECRYPT_ROLLBACK, actor.id)
    out = io.StringIO()
    call_command("open_pii_write_fence", "--operation", str(operation), "--actor-id", actor.id, stdout=out)
    assert out.getvalue().strip() == str(operation)
    fence = PiiMakerspaceWriteFence.objects.get(makerspace=space)
    assert fence.state == PiiMakerspaceWriteFence.State.OPEN and fence.operation_id is None
    audited = AuditLog.objects.filter(action="encryption.write_fence_opened").count()
    for _ in range(2):  # a rerun is the same refusal and moves nothing
        with pytest.raises(CommandError, match="Could not reopen the PII write fence."):
            call_command("open_pii_write_fence", "--operation", str(operation), "--actor-id", actor.id,
                         stdout=io.StringIO())
    assert PiiMakerspaceWriteFence.objects.get(makerspace=space).state == PiiMakerspaceWriteFence.State.OPEN
    assert AuditLog.objects.filter(action="encryption.write_fence_opened").count() == audited
    with pytest.raises(CommandError, match="--actor-id must reference an active superuser."):
        call_command("open_pii_write_fence", "--operation", str(operation), "--actor-id", 999999, stdout=io.StringIO())


def test_the_draft_option_covers_everybody_the_import_asks_for_and_creates_no_import(move_keys, tmp_path):  # noqa: F811
    import json

    with enabled_encryption():
        root = superadmin("cmd-draft-root")
        space = make_space("cmd-draft-source")
        get_or_create_active_dek(space.pk)
        manager = make_staff(space, username="cmd-draft-manager", email="manager@cmd-draft.test")
        move = moves.request_move(manager, space, "We are going self-hosted.")
        moves.decide(root, move, approve=True)
        pii_access.open_grant(root, space, "Exporting the space for its move")
        moves.start_export(root, move, move_keys["target"][1])
        done = moves.run_export(move.pk, move_keys["target"][1], root.pk)
        assert done.status == SelfHostMoveRequest.Status.EXPORTED, done.failure_code
        draft = tmp_path / "decisions.json"
        base = [f"--archive={done.artifact_path}", f"--sha256={done.artifact_sha256}", f"--actor-id={root.pk}"]
        call_command("import_portable_tenant_dump", *base, f"--decisions-draft={draft}", stdout=io.StringIO())
        rows = json.loads(draft.read_text(encoding="utf-8"))
        assert str(manager.pk) in {row["source_user_id"] for row in rows}
        assert "manager@" not in draft.read_text(encoding="utf-8")
        assert not TenantImportJob.objects.exists()
        with pytest.raises(CommandError, match="decisions_incomplete"):
            call_command("import_portable_tenant_dump", *base, f"--decisions={draft}", stdout=io.StringIO())

        User.objects.exclude(pk=root.pk).update(email="")  # same database: no email may clash
        for row in rows:
            row.update(identity_resolution="create_walk_in", membership_disposition="import_membership")
        draft.write_text(json.dumps(rows), encoding="utf-8")
        call_command("import_portable_tenant_dump", *base, f"--decisions={draft}", "--slug=cmd-draft-target",
                     stdout=io.StringIO())
        assert Makerspace.objects.get(slug="cmd-draft-target").lifecycle_state == "active"

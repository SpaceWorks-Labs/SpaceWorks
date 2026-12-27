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
        done = moves.run_export(move.pk, move_keys["target"][1], root.pk,
                                SelfHostMoveRequest.objects.get(pk=move.pk).export_attempt)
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
        with pytest.raises(CommandError, match="No closed PII write fence matches this operation."):
            call_command("open_pii_write_fence", "--operation", str(operation), "--actor-id", actor.id,
                         stdout=io.StringIO())
    assert PiiMakerspaceWriteFence.objects.get(makerspace=space).state == PiiMakerspaceWriteFence.State.OPEN
    assert AuditLog.objects.filter(action="encryption.write_fence_opened").count() == audited
    with pytest.raises(CommandError, match="--actor-id must reference an active superuser."):
        call_command("open_pii_write_fence", "--operation", str(operation), "--actor-id", 999999, stdout=io.StringIO())


def test_a_written_draft_links_creates_and_leaves_out(move_keys, tmp_path):  # noqa: F811
    """Decisions 2318 and 2340 from end to end: the draft, its hints, the filled-in file and the import."""
    import json

    from apps.makerspaces.models import MakerspaceMembership
    from tests.accounts.account_factories import make_membership
    from tests.data_export.portable_helpers import make_user

    with enabled_encryption():
        root = superadmin("cmd-draft-root")
        space = make_space("cmd-draft-source")
        get_or_create_active_dek(space.pk)
        manager = make_staff(space, username="cmd-draft-manager", email="manager@cmd-draft.test", password="travels-1")
        people = {name: make_user(f"cmd-draft-{name}") for name in ("created", "stranger", "left")}
        for person in people.values():
            person.set_password("travels-1")
            person.save(update_fields=["password"])
            make_membership(person, space)
        people["desk"] = make_staff(space, username="cmd-draft-desk", email="desk@cmd-draft.test", password="travels-1")
        here = make_user("cmd-draft-here")
        move = moves.request_move(manager, space, "We are going self-hosted.")
        moves.decide(root, move, approve=True)
        pii_access.open_grant(root, space, "Exporting the space for its move")
        moves.start_export(root, move, move_keys["target"][1])
        done = moves.run_export(move.pk, move_keys["target"][1], root.pk,
                                SelfHostMoveRequest.objects.get(pk=move.pk).export_attempt)
        assert done.status == SelfHostMoveRequest.Status.EXPORTED, done.failure_code
        # Same database: only the addresses of the stranger and of the second manager are still used by an account here.
        User.objects.filter(pk__in=[manager.pk, people["created"].pk, people["left"].pk]).update(email="")

        draft, out = tmp_path / "decisions.json", io.StringIO()
        base = [f"--archive={done.artifact_path}", f"--sha256={done.artifact_sha256}", f"--actor-id={root.pk}"]
        call_command("import_portable_tenant_dump", *base, f"--decisions-draft={draft}", stdout=out)
        stranger = people["stranger"].pk
        assert f"Entry {stranger}: account {stranger} here has the same address" in out.getvalue()
        assert out.getvalue().count("has the same address") == 2 and "@" not in out.getvalue()
        data = json.loads(draft.read_text(encoding="utf-8"))
        rows = {row["source_user_id"]: row for row in data["people"]}
        assert data["archive"] == done.artifact_sha256
        assert {str(manager.pk), *(str(person.pk) for person in people.values())} <= set(rows)
        assert not TenantImportJob.objects.exists()

        def run(*extra):
            draft.write_text(json.dumps(data), encoding="utf-8")
            call_command("import_portable_tenant_dump", *base, f"--decisions={draft}", *extra, stdout=io.StringIO())

        with pytest.raises(CommandError, match="decisions_refused"):
            run()
        for row in rows.values():
            row.update(identity_resolution="create_walk_in", membership_disposition="import_membership")
        with pytest.raises(CommandError, match=f"Entry {stranger}: account {stranger} here"):
            run()
        assert not TenantImportJob.objects.exists()

        rows[str(manager.pk)].update(identity_resolution="link_existing", target_user_id=here.pk, grant_staff_roles=True)
        with pytest.raises(CommandError, match=f"Entry {manager.pk}: account {here.pk} here has another address"):
            run()
        rows[str(manager.pk)]["other_address"] = True
        rows[str(stranger)]["without_address"] = rows[str(people["desk"].pk)]["without_address"] = True
        rows[str(people["left"].pk)]["membership_disposition"] = "no_membership"
        run("--slug=cmd-draft-target")
        target = Makerspace.objects.get(slug="cmd-draft-target")
        assert target.lifecycle_state == "active"
        assert MakerspaceMembership.staff_tracks.filter(makerspace=target, user=here, status="active").exists()
        job = TenantImportJob.objects.get(target_makerspace=target)
        arrived = {name: job.identity_decisions.get(source_user_id=str(person.pk)).target_user_id
                   for name, person in people.items()}
        # Without a membership and without any other record here, a person is not brought along at all.
        assert arrived.pop("left") is None
        made = {name: User.objects.get(pk=number) for name, number in arrived.items()}
        assert made["created"].email and made["created"].check_password("travels-1") and not made["created"].is_walk_in
        assert made["stranger"].is_walk_in and made["stranger"].email == "" and not made["stranger"].has_usable_password()
        members = set(MakerspaceMembership.objects.filter(makerspace=target).values_list("user_id", flat=True))
        assert {made["stranger"].pk, made["created"].pk} <= members
        # backend-B07-r6 F1: a manager who arrives without an address does not keep the role, and the report says so.
        role = MakerspaceMembership.staff_tracks.get(makerspace=target, user=made["desk"])
        assert made["desk"].is_walk_in and role.status == "revoked"
        assert [(row["source_user_id"], row["target_user_id"], row["role"]) for row in
                job.materialization_report["staff_roles_left_out"]] == [
                    (str(people["desk"].pk), made["desk"].pk, "space_manager")]
        assert AuditLog.objects.filter(action="tenant_migration.staff_roles_left_out", makerspace=target,
                                       target_id=str(made["desk"].pk)).count() == 1

        with pytest.raises(CommandError, match="already_imported.*cmd-draft-target"):
            run("--slug=cmd-draft-again")
        assert not Makerspace.objects.filter(slug="cmd-draft-again").exists()

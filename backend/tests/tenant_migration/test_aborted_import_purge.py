"""Purging an aborted import removes its data, its files and the people who came only with it (decision 2305)."""
from uuid import uuid4

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.utils import timezone

from apps.accounts import account_deletion
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.lifecycle_purge import purge
from apps.makerspaces.models import Makerspace
from apps.makerspaces.models_purge_receipts import TenantPurgeObjectReceipt
from apps.tenant_migration import aborted_import_purge
from apps.tenant_migration.deployment_keys import public_deployment_identity
from apps.tenant_migration.materialization import materialize_tenant
from apps.tenant_migration.models import MigrationReceipt, TenantImportJob
from apps.tenant_migration.pairing import approve_pairing
from apps.tenant_migration.receipts import issue_local_receipt
from tests.accounts.account_factories import make_membership
from tests.data_export.portable_helpers import make_space
from tests.tenant_migration.object_helpers import encryption_key, memory_objects  # noqa: F401
from tests.tenant_migration.protocol_helpers import external_identity, superadmin
from tests.tenant_migration.test_finalization_retry import _case

pytestmark = pytest.mark.django_db(transaction=True)


def _import(case, actor, *, state="aborted", signed=True):
    materialize_tenant(case.root, case.job, case.carried)
    job = TenantImportJob.objects.get(pk=case.job.pk)
    Makerspace.objects.filter(pk=job.target_makerspace_id).update(lifecycle_state=state)
    if signed:
        source, _key = external_identity("source-test")
        pairing = approve_pairing(
            actor=actor, migration_id=job.pk, source_tenant_id=job.source_makerspace_id,
            archive_digest=job.source_archive_digest, source=source, target=public_deployment_identity())
        with transaction.atomic():
            issue_local_receipt(pairing, MigrationReceipt.Operation.TARGET_ABORT)
    return Makerspace.objects.get(pk=job.target_makerspace_id), job.identity_decisions.get().target_user


@pytest.mark.parametrize("managed", [False, True])
def test_the_purge_takes_the_data_the_files_and_the_people(memory_objects, settings, managed):
    settings.MANAGED_POSTGRES = managed
    with _case(f"gone-{int(managed)}", memory_objects) as case:
        actor = superadmin(f"gone-{int(managed)}")
        space, person = _import(case, actor)
        assert person is not None and person.is_walk_in
        keys = set(case.job.import_objects.values_list("staging_key", flat=True))
        purge(space, actor)
        assert not Makerspace.objects.filter(pk=space.pk).exists()
        assert not User.objects.filter(pk=person.pk).exists()
        assert not TenantImportJob.objects.filter(pk=case.job.pk).exists()
        assert keys <= set(TenantPurgeObjectReceipt.objects.filter(
            source_makerspace_id_snapshot=space.pk).values_list("object_key", flat=True))
        assert AuditLog.objects.get(action="makerspace.purged").meta["people_deleted"] == 1
        # The receipt the old server needs outlives the copy.
        assert MigrationReceipt.objects.filter(migration_id=case.job.pk, operation="target_abort").exists()


def test_a_person_with_another_tie_stays_and_can_then_leave(memory_objects):
    with _case("tied", memory_objects) as case:
        actor = superadmin("tied")
        space, person = _import(case, actor)
        make_membership(person, make_space("other"))
        purge(space, actor)
        assert User.objects.filter(pk=person.pk).exists()
        with transaction.atomic():
            assert account_deletion._gates(account_deletion.tenant_ids(person)) == set()


@pytest.mark.parametrize("state, signed", [("importing", False), ("aborted", False), ("active", True)])
def test_a_space_that_could_still_open_is_refused(memory_objects, state, signed):
    with _case(f"live-{state}", memory_objects) as case:
        actor = superadmin(f"live-{state}")
        space, person = _import(case, actor, state=state, signed=signed)
        with pytest.raises(ValidationError):
            purge(space, actor)
        assert Makerspace.objects.filter(pk=space.pk).exists() and User.objects.filter(pk=person.pk).exists()


def _shell(person):
    shell = User(username=f"shell-{uuid4().hex}", account_kind="staff", is_active=False, access_status="suspended",
                 merged_into=person, merged_at=timezone.now())
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SET LOCAL session_replication_role = 'replica'")
        User.save_base(shell, force_insert=True)
    return shell


def test_a_merged_shell_goes_with_its_person_and_only_in_this_purge():
    person = User.objects.create_user("shell-person")
    shell = _shell(person)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config('app.tenant_purge_makerspace_id', '41', true)")
        assert aborted_import_purge.delete_imported_people((person.pk, shell.pk), 41) == 2
    assert not User._base_manager.filter(pk__in=(person.pk, shell.pk)).exists()


def test_a_person_stays_with_a_shell_that_has_to_stay():
    person, other = User.objects.create_user("shell-kept"), make_space("shell-other")
    shell = _shell(person)
    Makerspace.objects.filter(pk=other.pk).update(created_by=shell)
    assert aborted_import_purge._without_ties({person.pk, shell.pk}) == set()


@pytest.mark.parametrize("fields", [{"last_login": timezone.now()}, {"is_staff": True}])
def test_a_person_who_signed_in_or_runs_the_platform_stays(fields):
    person = User.objects.create_user("signed-in")
    User.objects.filter(pk=person.pk).update(**fields)
    assert aborted_import_purge._without_ties({person.pk}) == set()

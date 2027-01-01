"""Purging an aborted import removes its data, its files and the people who came only with it (decision 2305)."""
from uuid import uuid4

import pytest
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.utils import timezone

from apps.accounts import account_deletion
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.encryption.write_fence import fence_operation
from apps.makerspaces.lifecycle_purge import purge
from apps.makerspaces.models import Makerspace
from apps.evidence.models import EvidencePhoto
from apps.makerspaces.models_purge_receipts import TenantPurgeObjectReceipt
from apps.tenant_migration import aborted_import_purge
from apps.tenant_migration.deployment_keys import public_deployment_identity
from apps.tenant_migration.keys import collect_source_keys
from apps.tenant_migration.materialization import materialize_tenant
from apps.tenant_migration.models import MigrationReceipt, TenantImportJob
from apps.tenant_migration.object_import import rollback_import_objects
from apps.tenant_migration.pairing import approve_pairing
from apps.tenant_migration.receipts import issue_local_receipt
from tests.accounts.account_factories import make_membership
from tests.data_export.portable_helpers import make_space
from tests.purge_store_helpers import StoreClient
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
        meta = AuditLog.objects.get(action="makerspace.purged").meta
        assert (meta["people_deleted"], meta["people_kept"], meta["deleted_user_ids"]) == (1, 0, [person.pk])
        # The receipt the old server needs outlives the copy.
        assert MigrationReceipt.objects.filter(migration_id=case.job.pk, operation="target_abort").exists()


@pytest.mark.parametrize("change", [
    {"access_status": "restricted"}, {"email_verified_at": timezone.now()}, {"phone_verified_at": timezone.now()},
    {"self_registered_at": timezone.now()}, {"telegram_user_id": "42"}])
def test_a_person_changed_on_this_server_stays(memory_objects, change):
    with _case(f"changed-{next(iter(change))}", memory_objects) as case:
        actor = superadmin("changed")
        space, person = _import(case, actor)
        User._base_manager.filter(pk=person.pk).update(**change)
        purge(space, actor)
        assert User.objects.filter(pk=person.pk).exists()
        meta = AuditLog.objects.get(action="makerspace.purged").meta
        assert (meta["people_deleted"], meta["people_kept"], meta["deleted_user_ids"]) == (0, 1, [])


def test_money_the_old_server_settles_is_shown_and_kept_in_the_audit(memory_objects):
    from apps.payments.models import Donation, Payment
    from apps.space_controls.health import card
    with _case("owed", memory_objects) as case:
        actor = superadmin("owed")
        space, _person = _import(case, actor)
        # The copy's write fence stays closed; only the import's own operation wrote into it.
        with transaction.atomic(), fence_operation(case.job.pk):
            gift = Donation.objects.create(makerspace=space, created_by=actor, amount="12.50", currency="usd")
            Payment.objects.create(makerspace=space, subject_type="donation", subject_id=gift.pk, amount="12.50",
                                   currency="usd", created_by=actor, provider="unclaimed")
        assert card(space)["import_purge"] == {"people_recorded": True, "unsettled": {
            "pending_payments": {"usd": "12.50"}, "open_event_payouts_minor": {}}}
        purge(space, actor)
        assert AuditLog.objects.get(action="makerspace.purged").meta["unsettled_money"]["pending_payments"] == {
            "usd": "12.50"}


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
        assert aborted_import_purge.delete_imported_people((person.pk, shell.pk), 41) == sorted([person.pk, shell.pk])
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


def _import_again(case):
    """The operator exports the source again: another job, another digest, the same files."""
    first = case.job
    case.job = TenantImportJob.objects.create(
        source_archive_digest="e" * 64, storage_mode="versioned", status=TenantImportJob.Status.READY,
        expires_at=first.expires_at, actor=first.actor, **{field: getattr(first, field) for field in (
            "source_makerspace_id", "source_makerspace_slug", "source_makerspace_name", "source_deployment_id")})
    case.decide_walk_in(first.actor)
    materialize_tenant(case.root, case.job, collect_source_keys(Makerspace.objects.get(pk=first.source_makerspace_id)))
    case.job.refresh_from_db()
    Makerspace.objects.filter(pk=case.job.target_makerspace_id).update(lifecycle_state="active")
    return Makerspace.objects.get(pk=case.job.target_makerspace_id)


@pytest.fixture
def deleted(memory_objects, monkeypatch, settings):
    """What the purge deletes from the stand-in storage."""
    from types import SimpleNamespace

    from apps.makerspaces import purge_object_receipts
    gone = set()

    def delete(_client, *, bucket, key):
        kind = "public_image" if bucket == settings.PUBLIC_IMAGE_BUCKET else "private"
        memory_objects[kind].pop(key, None)
        gone.add((kind, key))
        return SimpleNamespace(absence_confirmed=True)

    monkeypatch.setattr(purge_object_receipts.storage, "_client", StoreClient)
    monkeypatch.setattr(purge_object_receipts, "delete_all_versions", delete)
    return gone


def test_the_files_of_the_next_import_survive_the_purge_of_the_aborted_one(memory_objects, deleted):
    with _case("again", memory_objects) as case:
        actor = superadmin("again")
        first, _person = _import(case, actor)
        rollback_import_objects(TenantImportJob.objects.select_related("target_makerspace", "actor").get(pk=case.job.pk))
        first_photo = EvidencePhoto.objects.get(makerspace=first)
        second = _import_again(case)
        photo = EvidencePhoto.objects.get(makerspace=second)
        assert photo.object_key != first_photo.object_key and second.logo_key != first.logo_key
        purge(first, actor)
        held = {photo.object_key, second.logo_key}
        assert not held & set(TenantPurgeObjectReceipt.objects.values_list("object_key", flat=True))
        assert ("private", first_photo.object_key) in deleted
        assert photo.object_key in memory_objects["private"] and second.logo_key in memory_objects["public_image"]


def test_two_copies_that_already_share_a_key_do_not_lose_the_file(memory_objects, deleted, settings):
    from datetime import timedelta

    from apps.makerspaces.purge_object_receipts import reconcile_purge_objects
    with _case("shared", memory_objects) as case:
        actor = superadmin("shared")
        first, _person = _import(case, actor)
        live = make_space("shared-live")
        Makerspace.objects.filter(pk=live.pk).update(logo_key=first.logo_key)
        # A receipt of an earlier purge, written before this check existed, is asked again as well.
        TenantPurgeObjectReceipt.objects.create(
            source_makerspace_id_snapshot=1, storage_endpoint=settings.AWS_S3_ENDPOINT_URL or "",
            bucket=settings.PUBLIC_IMAGE_BUCKET, object_key=first.logo_key, next_reconcile_at=timezone.now())
        purge(first, actor)
        reconcile_purge_objects(now=timezone.now() + timedelta(days=1), limit=1000)
        assert first.logo_key in memory_objects["public_image"]
        assert ("public_image", first.logo_key) not in deleted
        assert not TenantPurgeObjectReceipt.objects.filter(
            source_makerspace_id_snapshot=first.pk, object_key=first.logo_key).exists()

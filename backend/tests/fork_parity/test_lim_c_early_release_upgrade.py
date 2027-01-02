"""An applied migration name can represent either physical shape from the source builds."""

from datetime import timedelta
from importlib import import_module
from io import StringIO
from uuid import uuid4

import pytest
from django.apps import apps
from django.db import IntegrityError, connection, transaction
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.recorder import MigrationRecorder
from django.db.models.signals import pre_migrate
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.machines.models import CertificationGrant, CertificationType, MachineAccessGrant, MachineType
from apps.makerspaces.models import (
    AccountProfile, AccountTimelineEntry, MakerspaceMembership, MakerspaceRole, MemberProfile,
    PublicHandle, PublicHandleRedirect,
)
from tests.machines.certification_helpers import _member, _space


pytestmark = pytest.mark.django_db
SCHEMA_ACTION = "deployment.early_release_schema_repaired"
CONVERSION_ACTION = "machine_access.early_release_conversion_repaired"
PROFILE_MERGE = ("makerspaces", "0153_account_profile_merge")
CONSUMABLE_PROFILES = ("machines", "0041_consumable_profiles")
OLD_HANDLES = import_module("apps.makerspaces.migrations.0099_shared_page_handles")
OLD_CONVERSION_NOTE = import_module("apps.machines.migrations.0040_certifications_to_access_grants").NOTE


def _repair(capture, plan=(), state_apps=apps):
    output = StringIO()
    with capture(execute=True):
        pre_migrate.send(sender=apps.get_app_config("makerspaces"), apps=state_apps, using=connection.alias,
                         plan=plan, stdout=output, verbosity=0, interactive=False)
    return output.getvalue()


def _old_schema():
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        cursor.execute("ALTER TABLE makerspaces_accountprofile DROP COLUMN public_reconfirm_pending")
        for name, target in (("machaccess_one_live_machine", "machine_id"),
                             ("machaccess_one_live_type", "machine_type_id")):
            cursor.execute(f"DROP INDEX {name}")
            cursor.execute(f"CREATE UNIQUE INDEX {name} ON machines_machineaccessgrant (member_id, {target}) "
                           f"WHERE revoked_at IS NULL AND {target} IS NOT NULL")
    for model, name in ((PublicHandle, "public_handle_typed_owner"),
                        (PublicHandleRedirect, "redirect_handle_typed_owner")):
        with connection.schema_editor(atomic=False) as editor:
            current = next(item for item in model._meta.constraints if item.name == name)
            editor.remove_constraint(model, current)
            editor.add_constraint(model, type(current)(name=name, condition=OLD_HANDLES.owners()))


def _run_next_migrations(loader):
    # Replay the real dependents without reversing unrelated irreversible migrations. The 0041
    # tables are freshly created in a disposable schema with their dependencies in the test schema.
    with connection.schema_editor(atomic=False) as editor:
        loader.get_migration(*PROFILE_MERGE).apply(loader.project_state([PROFILE_MERGE], at_end=False), editor)
    schema = connection.ops.quote_name(f"lim_c_{uuid4().hex}")
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(f"CREATE SCHEMA {schema}")
        cursor.execute(f"SET LOCAL search_path TO {schema}, public")
        with connection.schema_editor(atomic=False) as editor:
            ahead = loader.get_migration(*CONSUMABLE_PROFILES).apply(
                loader.project_state([CONSUMABLE_PROFILES], at_end=False), editor,
            )
        assert ahead.apps.get_model("machines", "MachineTypeTemplate").objects.count() == 0
        transaction.set_rollback(True)


def _set_original_cutover():
    cutover = timezone.now()
    assert MigrationRecorder(connection).migration_qs.filter(
        app="machines", name="0040_certifications_to_access_grants",
    ).update(applied=cutover) == 1
    return cutover


def _global_type():
    return MachineType.objects.create(slug="lim-c-built-in", name="Shared laser", is_builtin=True)


def _certify(space, kind, membership, *, service, booking=False, expires=None):
    cert_type = CertificationType.objects.create(makerspace=space, machine_type=kind, name=membership.user.username,
                                                  is_required_for_service=service, is_required_for_booking=booking)
    return CertificationGrant.objects.create(membership=membership, certification_type=cert_type, expires_at=expires)


def test_earlier_schema_repairs_before_forward_migrations_and_keeps_rows(django_capture_on_commit_callbacks):
    space = _space("lim-c-old")
    other_space = _space("lim-c-other")
    user, membership = _member(space, "lim-c-owner")
    next_user, next_membership = _member(space, "lim-c-unmerged")
    profile = AccountProfile.objects.create(user=user, headline="Keep this profile")
    old_profile = MemberProfile.objects.create(membership=membership)
    MemberProfile.objects.create(membership=next_membership, headline="Merge this profile")
    handle = PublicHandle.objects.create(user=user, profile=old_profile, handle="lim-c-owner", changed_at=timezone.now())
    redirect = PublicHandleRedirect.objects.create(user=user, profile=old_profile, handle="lim-c-old-handle",
                                                   released_at=timezone.now(), expires_at=timezone.now() + timedelta(days=30))
    kind = _global_type()
    grant = MachineAccessGrant.objects.create(makerspace=space, member=user, machine_type=kind, note="Keep this grant")
    loader = MigrationLoader(connection)
    plan = [(loader.get_migration(*key), False) for key in (PROFILE_MERGE, CONSUMABLE_PROFILES)]
    _old_schema()

    output = _repair(django_capture_on_commit_callbacks, plan, loader.project_state().apps)
    assert output.count("SpaceWorks pre-1.0 repair: ") == 1
    audit = AuditLog.objects.get(action=SCHEMA_ACTION)
    assert audit.actor_id is None and audit.makerspace_id is None
    assert audit.meta == {"schema_objects": [
        "makerspaces_accountprofile.public_reconfirm_pending",
        "makerspaces_publichandle.public_handle_typed_owner",
        "makerspaces_publichandleredirect.redirect_handle_typed_owner",
        "machines_machineaccessgrant.machaccess_one_live_machine",
        "machines_machineaccessgrant.machaccess_one_live_type",
    ]}
    for schema_object in audit.meta["schema_objects"]:
        assert schema_object in output

    _run_next_migrations(loader)
    profile.refresh_from_db()
    assert (profile.headline, profile.public_reconfirm_pending) == ("Keep this profile", False)
    assert AccountProfile.objects.get(user=next_user).headline == "Merge this profile"
    assert PublicHandle.objects.get(pk=handle.pk).profile_id == old_profile.pk
    assert PublicHandleRedirect.objects.get(pk=redirect.pk).profile_id == old_profile.pk
    PublicHandle.objects.filter(pk=handle.pk).update(profile_id=None)
    PublicHandleRedirect.objects.filter(pk=redirect.pk).update(profile_id=None)
    with pytest.raises(IntegrityError) as invalid_owner, transaction.atomic():
        PublicHandle.objects.filter(pk=handle.pk).update(user_id=None)
    assert invalid_owner.value.__cause__.pgcode == "23514"
    assert invalid_owner.value.__cause__.diag.constraint_name == "public_handle_typed_owner"
    assert MachineAccessGrant.objects.get(pk=grant.pk).note == "Keep this grant"
    MachineAccessGrant.objects.create(makerspace=other_space, member=user, machine_type=kind)
    with pytest.raises(IntegrityError) as duplicate, transaction.atomic():
        MachineAccessGrant.objects.create(makerspace=space, member=user, machine_type=kind)
    assert duplicate.value.__cause__.pgcode == "23505"
    assert duplicate.value.__cause__.diag.constraint_name == "machaccess_one_live_type"
    assert _repair(django_capture_on_commit_callbacks) == ""
    assert AuditLog.objects.filter(action=SCHEMA_ACTION).count() == 1


def test_early_conversion_repairs_missing_space_and_purpose_without_reinstating_revoked_grants(
    django_capture_on_commit_callbacks,
):
    first, second = _space("lim-c-first"), _space("lim-c-second")
    kind = _global_type()
    user, membership = _member(first, "lim-c-certified")
    second_membership = MakerspaceMembership.objects.create(
        makerspace=second, user=user, role=MakerspaceMembership.Role.CUSTOM,
        assigned_role=MakerspaceRole.objects.get(makerspace=second, slug="member"),
    )
    revoked, revoked_membership = _member(second, "lim-c-revoked")
    now = timezone.now()
    short, long = now + timedelta(days=1), now + timedelta(days=20)
    service = _certify(first, kind, membership, service=True, expires=long)
    booking = CertificationType.objects.create(makerspace=first, machine_type=kind, name="Booking induction",
                                                is_required_for_booking=True)
    booking_grant = CertificationGrant.objects.create(membership=membership, certification_type=booking,
                                                       expires_at=short)
    second_cert = _certify(second, kind, second_membership, service=True, expires=long)
    revoked_cert = CertificationGrant.objects.create(
        membership=revoked_membership, certification_type=second_cert.certification_type, expires_at=long,
    )
    purpose_only, purpose_membership = _member(first, "lim-c-service-only")
    CertificationGrant.objects.create(membership=purpose_membership, certification_type=service.certification_type,
                                      expires_at=long)
    unqualified, unqualified_membership = _member(second, "lim-c-never-certified")
    cutover = _set_original_cutover()
    CertificationGrant.objects.create(membership=unqualified_membership, certification_type=second_cert.certification_type,
                                      granted_at=cutover + timedelta(seconds=1))
    early = MachineAccessGrant.objects.create(makerspace=first, member=user, machine_type=kind,
                                               granted_at=booking_grant.granted_at, expires_at=short,
                                               source="migration", note=OLD_CONVERSION_NOTE)
    revoked_at = cutover + timedelta(seconds=2)
    revoked_access = MachineAccessGrant.objects.create(makerspace=second, member=revoked, machine_type=kind,
                                                        granted_at=revoked_cert.granted_at, expires_at=long,
                                                        source="migration", note=OLD_CONVERSION_NOTE, revoked_at=revoked_at)

    output = _repair(django_capture_on_commit_callbacks)

    assert output.count("SpaceWorks pre-1.0 repair: ") == 2
    assert not AuditLog.objects.filter(action=SCHEMA_ACTION).exists()
    assert dict(AuditLog.objects.filter(action=CONVERSION_ACTION).values_list("makerspace_id", "meta")) == {
        first.pk: {"grants_created": 1, "grant_expiries_corrected": 1},
        second.pk: {"grants_created": 1, "grant_expiries_corrected": 0},
    }
    early.refresh_from_db()
    assert (early.granted_at, early.expires_at, early.note) == (booking_grant.granted_at, long, OLD_CONVERSION_NOTE)
    restored = MachineAccessGrant.objects.get(makerspace=second, member=user, machine_type=kind)
    assert (restored.granted_at, restored.expires_at, restored.source) == (second_cert.granted_at, long, "migration")
    assert MachineAccessGrant.objects.get(makerspace=first, member=purpose_only, machine_type=kind).expires_at == long
    assert list(MachineAccessGrant.objects.filter(member=revoked).values_list("pk", "revoked_at")) == [
        (revoked_access.pk, revoked_at),
    ]
    assert not MachineAccessGrant.objects.filter(member=unqualified).exists()
    assert CertificationGrant.objects.get(pk=service.pk).expires_at == long
    assert _repair(django_capture_on_commit_callbacks) == ""
    assert AuditLog.objects.filter(action=CONVERSION_ACTION).count() == 2


def test_current_schema_and_conversion_are_a_no_op(django_capture_on_commit_callbacks):
    space = _space("lim-c-current")
    user, membership = _member(space, "lim-c-current-member")
    kind = _global_type()
    cert = _certify(space, kind, membership, service=True, expires=timezone.now() + timedelta(days=1))
    profile = AccountProfile.objects.create(user=user, headline="Current profile", public_reconfirm_pending=True)
    _set_original_cutover()
    grant = MachineAccessGrant.objects.create(makerspace=space, member=user, machine_type=kind,
                                              granted_at=cert.granted_at, expires_at=cert.expires_at,
                                              source="migration", note=OLD_CONVERSION_NOTE)
    with connection.cursor() as cursor:
        cursor.execute("SELECT 'machaccess_one_live_machine'::regclass::oid, 'machaccess_one_live_type'::regclass::oid")
        old_indexes = cursor.fetchone()

    assert _repair(django_capture_on_commit_callbacks) == ""

    with connection.cursor() as cursor:
        cursor.execute("SELECT 'machaccess_one_live_machine'::regclass::oid, 'machaccess_one_live_type'::regclass::oid")
        assert cursor.fetchone() == old_indexes
    assert list(MachineAccessGrant.objects.values_list("pk", "expires_at")) == [(grant.pk, cert.expires_at)]
    assert AccountProfile.objects.get(pk=profile.pk).public_reconfirm_pending is True
    assert not AuditLog.objects.filter(action__in=(SCHEMA_ACTION, CONVERSION_ACTION)).exists()


def test_failed_schema_validation_rolls_back_the_whole_repair(django_capture_on_commit_callbacks):
    space = _space("lim-c-invalid")
    user, _ = _member(space, "lim-c-invalid-timeline")
    profile = AccountProfile.objects.create(user=user)
    _old_schema()
    with connection.cursor() as cursor:
        cursor.execute("ALTER TABLE makerspaces_accounttimelineentry DROP CONSTRAINT account_timeline_date_order")
    bad = AccountTimelineEntry.objects.create(profile=profile, kind="experience", title="Preserve invalid source",
                                              start="2025-01-02", end="2025-01-01")
    with pytest.raises(IntegrityError) as error:
        _repair(django_capture_on_commit_callbacks)
    assert error.value.__cause__.pgcode == "23514"
    assert error.value.__cause__.diag.constraint_name == "account_timeline_date_order"
    with connection.cursor() as cursor:
        columns = connection.introspection.get_table_description(cursor, "makerspaces_accountprofile")
    assert "public_reconfirm_pending" not in {column.name for column in columns}
    assert AccountTimelineEntry.objects.get(pk=bad.pk).title == "Preserve invalid source"
    assert not AuditLog.objects.filter(action__in=(SCHEMA_ACTION, CONVERSION_ACTION)).exists()

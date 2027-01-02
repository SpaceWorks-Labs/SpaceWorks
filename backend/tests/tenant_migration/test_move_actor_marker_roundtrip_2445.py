"""Decision 2445: the "name not carried over" marker, moved twice, and the audit trail still verifying.

Needs PostgreSQL 16.
"""
import csv
from contextlib import contextmanager
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.imported import actor_not_carried
from apps.audit.models import AuditLog
from apps.audit.verification import AuditMacStatus, classify_audit_row
from apps.data_export.runner import build_archive
from apps.makerspaces.models import Makerspace
from apps.tenant_migration.keys import collect_source_keys
from apps.tenant_migration.materialization import materialize_tenant
from apps.tenant_migration.models import ImportIdentityDecision, TenantImportJob
from apps.tenant_migration.object_export import capture_tenant_objects
from tests.data_export.portable_helpers import make_job, make_space, make_user
from tests.encryption.conftest import enabled_encryption
from tests.tenant_migration.materialization_helpers import SimpleImportCase, portable_import_case
from tests.tenant_migration.object_helpers import memory_objects  # noqa: F401 - fixture
from tests.tenant_migration.test_creator_portability_roundtrip import activate

pytestmark = pytest.mark.django_db(transaction=True)
BACKENDS = {"private": "versioned", "public_image": "versioned"}


def _import(case, space, slug):
    capture_tenant_objects(case.root, space, BACKENDS)
    case.release_non_regenerable_identities()
    result = materialize_tenant(case.root, case.job, case.carried, batch_size=2,
                                target_identity={"name": slug, "slug": slug})
    return Makerspace.objects.get(pk=result.target_makerspace_id)


@contextmanager
def _second_move(space, actor):
    """The same archive-to-job steps as `portable_import_case`, for a space that already holds its data."""
    root, manifest, tempdir = build_archive(make_job(space, actor), page_size=2, package=False)
    job = TenantImportJob.objects.create(
        source_archive_digest="e" * 64, source_makerspace_id=str(space.pk), source_makerspace_slug=space.slug,
        source_makerspace_name=space.name, source_deployment_id="source-test-2", actor=actor,
        storage_mode="versioned", status=TenantImportJob.Status.READY,
        expires_at=timezone.now() + timedelta(days=1))
    with (root / "global" / "users.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            ImportIdentityDecision.objects.create(
                job=job, source_user_id=row["id"], source_email=row.get("email", ""),
                identity_resolution=ImportIdentityDecision.IdentityResolution.CREATE_WALK_IN,
                membership_disposition=ImportIdentityDecision.MembershipDisposition.IMPORT_MEMBERSHIP)
    try:
        yield SimpleImportCase(root=root, job=job, carried=collect_source_keys(space))
    finally:
        tempdir.cleanup()


def _assert_entries(space):
    person = AuditLog.objects.get(makerspace=space, action="moved.person")
    system = AuditLog.objects.get(makerspace=space, action="moved.system")
    assert person.actor_id is None and system.actor_id is None
    assert actor_not_carried(person) and not actor_not_carried(system)
    # Imported history carries no MAC of this deployment; the marker must not turn that into a mismatch.
    assert classify_audit_row(person, cutover_cache={}, verify_batch=False) is AuditMacStatus.UNATTESTED
    call_command("verify_audit_macs")  # raises on a mismatch or a stripped MAC anywhere


def test_the_marker_survives_two_moves_and_the_audit_trail_verifies(memory_objects):  # noqa: F811
    def prepare(space, user, _request):
        audit.record(user, "moved.person", makerspace=space)
        audit.record(None, "moved.system", makerspace=space)

    with enabled_encryption():
        user, source = make_user("marker-mover"), make_space("marker-source")
        with portable_import_case(source, user, prepare_source=prepare) as case:
            case.decide_walk_in(user)
            first = _import(case, source, "marker-first")
            activate(case, first)
        _assert_entries(first)

        with _second_move(first, make_user("marker-second-mover")) as again:
            second = _import(again, first, "marker-second")
        _assert_entries(second)

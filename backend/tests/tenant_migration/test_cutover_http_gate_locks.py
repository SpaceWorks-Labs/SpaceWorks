"""The cutover routes take the source-gate EXCLUSIVE lock themselves, so the request middleware must not also hold a SHARED one.

CUTOVER-DEADLOCK lane (after 1169): the quiesce/archive/recover routes are gate-exempt, and the middleware used to take the tenant shared
boundary for exempt routes too -- on a dedicated lock-only connection. The view then asked for `pg_advisory_xact_lock` on the request's
own connection and waited forever on its own request's shared hold. These tests drive the real middleware over HTTP (committed rows, so
the second connection really contends) and fail fast, not hang, if that regresses.
"""
import faulthandler
import uuid
from datetime import timedelta

import pytest
from cryptography.fernet import Fernet
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.data_export.models import DataExportJob
from apps.makerspaces.models import Makerspace
from apps.tenant_migration.models import (
    DisclosureClosureApproval,
    MigrationReceipt,
    SourceMigrationGate,
    TenantMigrationExportJob,
)
from tests.tenant_migration.protocol_helpers import DIGEST, signed_envelope, source_pairing, superadmin

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def hang_guard(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")
    faulthandler.dump_traceback_later(120, exit=True)
    yield
    faulthandler.cancel_dump_traceback_later()


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _quiesced_gate(space, actor, owner_id, token=7):
    now = timezone.now()
    return SourceMigrationGate.objects.create(
        makerspace=space, state=SourceMigrationGate.State.QUIESCED, owner_id=owner_id, fencing_token=token,
        actor=actor, heartbeat_at=now, lease_expires_at=now + timedelta(hours=1), presign_drain_until=now, quiesced_at=now,
    )


def _export(space, actor, owner_id, token=7):
    approval = DisclosureClosureApproval.objects.create(
        makerspace=space, closure_digest="a" * 64, identity_ids=[], approved_identity_ids=[], approved_by=actor,
    )
    job = DataExportJob.objects.create(
        makerspace=space, requested_by=actor, fidelity="PORTABLE", status=DataExportJob.Status.AVAILABLE,
        object_key=f"tenant-migrations/{space.pk}/gate.tar.age",
        manifest={"source": {"gate": {"owner_id": str(owner_id), "fencing_token": token}}},
        expires_at=timezone.now() + timedelta(days=1),
    )
    return TenantMigrationExportJob.objects.create(
        export_job=job, disclosure_approval=approval, closure_digest=approval.closure_digest,
        target_age_recipient="age1targetrecipient000000000000", archive_digest=DIGEST,
    )


def test_quiesce_over_http_reasserts_the_lease_without_self_deadlock():
    actor = superadmin("cutdl-quiesce")
    space = Makerspace.objects.create(name="Quiesce HTTP", slug="cutdl-quiesce")
    owner = uuid.uuid4()
    _quiesced_gate(space, actor, owner)
    export = _export(space, actor, owner)

    response = _client(actor).post(reverse("tenant-migration-source-quiesce", args=(space.pk, export.pk)), {}, format="json")

    assert response.status_code == 200
    assert "archive" in response.data["message"].lower()
    assert SourceMigrationGate.objects.get(makerspace=space).state == SourceMigrationGate.State.QUIESCED


def test_archive_over_http_retires_the_quiesced_source_without_self_deadlock():
    actor = superadmin("cutdl-archive")
    space = Makerspace.objects.create(name="Archive HTTP", slug="cutdl-archive")
    pairing, _target, _private = source_pairing(actor, space)
    owner = uuid.uuid4()
    _quiesced_gate(space, actor, owner)
    _export(space, actor, owner)

    response = _client(actor).post(reverse("tenant-migration-source-archive", args=(space.pk, pairing.pk)), {}, format="json")

    assert response.status_code == 200
    assert response.data["receipt"]["payload"]["operation"] == MigrationReceipt.Operation.SOURCE_CUTOVER
    space.refresh_from_db()
    assert space.archived_at is not None
    assert SourceMigrationGate.objects.get(makerspace=space).state == SourceMigrationGate.State.MIGRATED_OUT


def test_recover_over_http_reopens_the_archived_source_without_self_deadlock():
    from apps.tenant_migration import cutover
    actor = superadmin("cutdl-recover")
    space = Makerspace.objects.create(name="Recover HTTP", slug="cutdl-recover")
    pairing, target, target_private = source_pairing(actor, space)
    owner = uuid.uuid4()
    _quiesced_gate(space, actor, owner)
    _export(space, actor, owner)
    cutover.retire_source(pairing=pairing, makerspace=space, actor=actor)
    abort = signed_envelope(pairing, MigrationReceipt.Operation.TARGET_ABORT, target, target_private)

    response = _client(actor).post(
        reverse("tenant-migration-source-recover", args=(space.pk, pairing.pk)), {"receipt": abort}, format="json",
    )

    assert response.status_code == 200
    assert response.data["receipt"] == abort
    space.refresh_from_db()
    assert space.archived_at is None

"""A source retires only while its gate still carries the authority its archive was made under."""
from datetime import timedelta
import uuid

import pytest
from cryptography.fernet import Fernet
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from apps.tenant_migration import cutover, source_gate
from apps.tenant_migration.cutover_authority import record_command_archive
from apps.tenant_migration.gate_errors import SourceMigrationOwnershipError
from apps.tenant_migration.models import MigratedOutHandoff, SourceMigrationGate, TenantMigrationExportJob
from apps.tenant_migration.protocol_errors import TransitionConflictError
from tests.tenant_migration.protocol_helpers import DIGEST, source_pairing, superadmin
from tests.tenant_migration.test_cutover_http_gate_locks import _export, _quiesced_gate

pytestmark = pytest.mark.django_db(transaction=True)
State = SourceMigrationGate.State


@pytest.fixture(autouse=True)
def encryption_key(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")


@pytest.fixture
def frozen():
    actor = superadmin("authority")
    space = Makerspace.objects.create(name="Authority", slug="authority-source")
    owner = uuid.uuid4()
    gate = _quiesced_gate(space, actor, owner)
    export = _export(space, actor, owner)
    pairing, _target, _key = source_pairing(actor, space)
    return actor, space, gate, export, pairing


def _refreeze(space, actor):
    """Expire the lease, reopen the space, and freeze it again for a later export."""
    SourceMigrationGate.objects.filter(makerspace=space).update(lease_expires_at=timezone.now() - timedelta(minutes=1))
    source_gate.recover_expired(space, actor)
    lease = source_gate.claim(space, actor)
    SourceMigrationGate.objects.filter(makerspace=space).update(state=State.QUIESCED, quiesced_at=timezone.now())
    return lease


def test_a_source_that_was_reopened_since_its_export_is_not_retired(frozen):
    actor, space, _gate, _export_row, pairing = frozen
    _refreeze(space, actor)
    with pytest.raises(TransitionConflictError, match="Export again and pair again"):
        cutover.retire_source(pairing=pairing, makerspace=space, actor=actor)
    space.refresh_from_db()
    assert space.archived_at is None
    assert SourceMigrationGate.objects.get(makerspace=space).state == State.QUIESCED
    assert not MigratedOutHandoff.objects.exists()


def test_a_replay_returns_the_same_receipt_after_the_export_row_is_gone(frozen):
    actor, space, _gate, export, pairing = frozen
    first = cutover.retire_source(pairing=pairing, makerspace=space, actor=actor)
    TenantMigrationExportJob.objects.all().delete()
    export.export_job.delete()
    assert cutover.retire_source(pairing=pairing, makerspace=space, actor=actor) == first
    client = APIClient()
    client.force_authenticate(actor)
    response = client.post(reverse("tenant-migration-source-archive", args=(space.pk, pairing.pk)), {}, format="json")
    assert response.status_code == 200
    assert response.data["receipt"] == first


def test_the_command_line_export_records_its_authority_and_can_retire(frozen):
    actor, space, gate, export, pairing = frozen
    TenantMigrationExportJob.objects.all().delete()
    export.export_job.delete()
    with pytest.raises(TransitionConflictError):
        cutover.retire_source(pairing=pairing, makerspace=space, actor=actor)
    authority = {"owner_id": str(gate.owner_id), "fencing_token": gate.fencing_token}
    record_command_archive(space, DIGEST, authority)
    record_command_archive(space, DIGEST, authority)
    gate.refresh_from_db()
    assert gate.archive_records == [{"archive_digest": DIGEST, **authority}]
    assert AuditLog.objects.filter(action="tenant_migration.source_gate_archive_recorded").count() == 1
    assert cutover.retire_source(pairing=pairing, makerspace=space, actor=actor)


def test_a_new_freeze_forgets_archives_made_under_the_old_one(frozen):
    actor, space, gate, _export_row, _pairing = frozen
    authority = {"owner_id": str(gate.owner_id), "fencing_token": gate.fencing_token}
    record_command_archive(space, DIGEST, authority)
    _refreeze(space, actor)
    gate.refresh_from_db()
    assert gate.archive_records == []
    with pytest.raises(SourceMigrationOwnershipError):
        record_command_archive(space, DIGEST, authority)


def test_renewing_a_reopened_source_is_refused_and_leaves_it_open(frozen):
    actor, space, _gate, export, _pairing = frozen
    SourceMigrationGate.objects.filter(makerspace=space).update(lease_expires_at=timezone.now() - timedelta(minutes=1))
    source_gate.recover_expired(space, actor)
    client = APIClient()
    client.force_authenticate(actor)
    detail = reverse("tenant-migration-export-detail", args=(space.pk, export.pk))
    assert client.get(detail).data["source_freeze"] == "stale"
    response = client.post(reverse("tenant-migration-source-quiesce", args=(space.pk, export.pk)), {}, format="json")
    assert response.status_code == 409
    assert "Export again and pair again" in response.data["detail"]
    assert SourceMigrationGate.objects.get(makerspace=space).state == State.OPEN


def test_an_archive_of_another_tenant_is_concealed(frozen):
    actor, _space, _gate, _export_row, pairing = frozen
    other = Makerspace.objects.create(name="Other", slug="authority-other")
    client = APIClient()
    client.force_authenticate(actor)
    response = client.post(reverse("tenant-migration-source-archive", args=(other.pk, pairing.pk)), {}, format="json")
    assert response.status_code == 404

"""An operator ends a pause nobody uses any more, and only that (decision 2269, backend-B07-r2 F3)."""
import uuid
from datetime import timedelta

import pytest
from cryptography.fernet import Fernet
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from apps.tenant_migration import cutover, source_gate_reopen
from apps.tenant_migration.gate_errors import SourceMigrationRecoveryError
from apps.tenant_migration.models import SourceMigrationGate, TenantMigrationExportJob
from apps.tenant_migration.models_selfhost_move import SelfHostMoveRequest
from apps.tenant_migration.protocol_errors import TransitionConflictError
from tests.accounts.reauth_helpers import session_token
from tests.r2_superadmin_local.rcp_control import super_client
from tests.tenant_migration.protocol_helpers import source_pairing, superadmin
from tests.tenant_migration.test_cutover_http_gate_locks import _export, _quiesced_gate

pytestmark = pytest.mark.django_db(transaction=True)
ROUTE = "tenant-migration-source-pause"


@pytest.fixture(autouse=True)
def encryption_key(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")


def _paused(suffix, *, expired=False, export="available"):
    """A space frozen by a console export (its job id owns the gate, as in production)."""
    actor = superadmin(suffix)
    space = Makerspace.objects.create(name=f"Forge {suffix}", slug=suffix)
    job = _export(space, actor, uuid.uuid4()).export_job if export else None
    gate = _quiesced_gate(space, actor, job.pk if job else uuid.uuid4())
    if job:
        job.manifest = {"source": {"gate": {"owner_id": str(job.pk), "fencing_token": 7}}}
        job.status, job.deadline_at = export, timezone.now() + timedelta(minutes=30)
        job.save()
    if expired:
        SourceMigrationGate.objects.filter(pk=gate.pk).update(lease_expires_at=timezone.now() - timedelta(minutes=1))
    return actor, space


@pytest.fixture
def client_for(monkeypatch, settings):
    def make(user, *, recent=True):
        client = APIClient()
        client.force_authenticate(user, token=session_token(user))
        if user.is_superuser:  # a platform session is accepted from the platform staff origin only
            client.credentials(HTTP_ORIGIN=settings.PLATFORM_STAFF_ORIGINS[0])
        if recent:
            monkeypatch.setattr("apps.tenant_migration.views_reopen.require_recent_reauth", lambda _request: None)
        return client
    return make


def _state(space):
    return SourceMigrationGate.objects.get(makerspace=space).state


def test_an_unused_pause_ends_on_request(client_for):
    actor, space = _paused("pause-expired", expired=True)
    url, body = reverse(ROUTE, args=(space.pk,)), {"confirm": space.name, "fencing_token": 7}
    refused = client_for(actor, recent=False).post(url, body, format="json")
    assert refused.status_code == 403 and refused.data["code"] == "recent_reauth_required"
    client = client_for(actor)
    shown = client.get(url).data
    assert (shown["state"], shown["can_reopen"], shown["fencing_token"]) == ("paused", True, 7)
    assert client.post(url, {**body, "confirm": "Other"}, format="json").status_code == 400
    assert client.post(url, {**body, "fencing_token": 6}, format="json").status_code == 409
    assert _state(space) == "quiesced"

    done = client.post(url, body, format="json")
    assert done.status_code == 200 and done.data["state"] == "open"
    assert AuditLog.objects.filter(action="tenant_migration.source_pause_ended", makerspace=space, actor=actor).count() == 1
    # The archive made in that pause can no longer retire the space.
    pairing, _target, _key = source_pairing(actor, space)
    with pytest.raises(TransitionConflictError):
        cutover.retire_source(pairing=pairing, makerspace=space, actor=actor)
    assert TenantMigrationExportJob.objects.filter(export_job__makerspace=space).exists()


@pytest.mark.parametrize("export, expired, reason", [
    ("available", False, ""), ("failed", False, ""), ("running", False, "running"), ("running", True, "running"),
    ("pending", True, "running"), (None, False, "held"), (None, True, ""),
])
def test_only_a_finished_owner_or_an_expired_pause_can_end(export, expired, reason):
    actor, space = _paused(f"pause-{export}-{expired}".lower(), expired=expired, export=export)
    shown = source_gate_reopen.pause_status(space)
    assert (shown["can_reopen"], shown["reason"]) == (not reason, reason)
    if reason:
        with pytest.raises(SourceMigrationRecoveryError):
            source_gate_reopen.end_pause(space, actor, fencing_token=7)
        assert _state(space) == "quiesced"
    else:
        source_gate_reopen.end_pause(space, actor, fencing_token=7)
        assert _state(space) == "open"


def test_a_worker_that_holds_the_lock_keeps_its_pause(monkeypatch):
    actor, space = _paused("pause-locked", expired=True)
    monkeypatch.setattr(source_gate_reopen, "try_acquire_exclusive", lambda _pk: False)
    with pytest.raises(SourceMigrationRecoveryError):
        source_gate_reopen.end_pause(space, actor, fencing_token=7)
    assert _state(space) == "quiesced"


def test_a_restore_that_is_applying_keeps_its_pause(monkeypatch):
    from apps.backup.models import MakerspaceRestoreOperation as Op
    actor, space = _paused("pause-restore", expired=True, export=None)
    from types import SimpleNamespace
    row = SimpleNamespace(stage=Op.Stage.APPLYING, Stage=Op.Stage)
    fake = SimpleNamespace(objects=SimpleNamespace(filter=lambda **_: SimpleNamespace(first=lambda: row)))
    monkeypatch.setattr(source_gate_reopen, "MakerspaceRestoreOperation", fake)
    with pytest.raises(SourceMigrationRecoveryError):
        source_gate_reopen.end_pause(space, actor, fencing_token=7)
    row.stage = Op.Stage.FAILED
    source_gate_reopen.end_pause(space, actor, fencing_token=7)
    assert _state(space) == "open"


def test_a_moved_space_is_not_a_pause():
    actor, space = _paused("pause-moved")
    pairing, _target, _key = source_pairing(actor, space)
    cutover.retire_source(pairing=pairing, makerspace=space, actor=actor)
    assert source_gate_reopen.pause_status(space)["state"] == "migrated_out"
    with pytest.raises(SourceMigrationRecoveryError):
        source_gate_reopen.end_pause(space, actor, fencing_token=7)


def test_an_open_space_has_no_pause_to_end(client_for):
    actor = superadmin("pause-open")
    space = Makerspace.objects.create(name="Open", slug="pause-open")
    client, url = client_for(actor), reverse(ROUTE, args=(space.pk,))
    assert client.get(url).data["state"] == "open"
    assert client.post(url, {"confirm": "Open", "fencing_token": 0}, format="json").status_code == 409
    person = User.objects.create_user(username="pause-person", email="pause-person@example.test", password="pw")
    assert client_for(person).get(url).status_code == 404  # an outsider is not told the space has a console


@pytest.mark.parametrize("status, reopens", [("exported", True), ("exporting", False)])
def test_the_control_page_reopens_after_a_finished_self_host_export(status, reopens):
    actor, space = _paused(f"pause-control-{status}", export=None)
    owner = SourceMigrationGate.objects.get(makerspace=space).owner_id
    move = SelfHostMoveRequest.objects.create(makerspace=space, status=status, export_attempt=owner)
    _root, client = super_client()
    url = reverse("admin:tenant_migration_selfhostmoverequest_run", args=[move.pk])
    page = client.get(url).content.decode()
    assert "Reopen this space" in page and ('name="fencing_token"' in page) == reopens
    client.post(url, {"action": "reopen", "confirm": "wrong", "fencing_token": "7"})
    assert _state(space) == "quiesced"
    client.post(url, {"action": "reopen", "confirm": space.name, "fencing_token": "7"})
    assert _state(space) == ("open" if reopens else "quiesced")

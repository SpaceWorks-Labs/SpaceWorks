"""Listing moves and reading their receipts signs and changes nothing (screens-01b-r2 F3)."""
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
from apps.tenant_migration import cutover
from apps.tenant_migration.models import MigratedOutHandoff, MigrationPairing, MigrationReceipt, SourceMigrationGate
from tests.tenant_migration.protocol_helpers import (
    external_identity, import_job, signed_envelope, source_pairing, superadmin, target_pairing,
)
from tests.tenant_migration.test_cutover_http_gate_locks import _export, _quiesced_gate

pytestmark = pytest.mark.django_db(transaction=True)
MOVES = "tenant-migration-moves"


@pytest.fixture(autouse=True)
def encryption_key(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")


@pytest.fixture
def moved():
    actor = superadmin("moves")
    space = Makerspace.objects.create(name="Moved", slug="moves-moved")
    owner = uuid.uuid4()
    _quiesced_gate(space, actor, owner)
    _export(space, actor, owner)
    pairing, target, key = source_pairing(actor, space)
    receipt = cutover.retire_source(pairing=pairing, makerspace=space, actor=actor)
    return actor, space, pairing, receipt, (target, key)


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _state():
    return [list(model.objects.order_by("pk").values())
            for model in (MigratedOutHandoff, MigrationReceipt, SourceMigrationGate, MigrationPairing)]


def _move_receipt(move_id):
    return reverse("tenant-migration-move-receipt", args=(move_id,))


def test_an_old_move_is_listed_and_a_space_that_was_only_archived_is_not(moved):
    actor, space, pairing, _receipt, _peer = moved
    Makerspace.objects.create(name="Only archived", slug="moves-archived", archived_at=timezone.now())
    source, _key = external_identity("source-deployment")
    MigrationPairing.objects.bulk_create([MigrationPairing(
        migration_id=uuid.uuid4(), source_tenant_id="1", archive_digest="b" * 64, approved_by=actor,
        source_deployment_id=source["deployment_id"], source_public_key=source["public_key"],
        source_fingerprint=source["fingerprint"], target_deployment_id="t", target_public_key="k",
        target_fingerprint="f",
    ) for _ in range(25)])
    body = _client(actor).get(reverse(MOVES)).json()
    assert body["count"] == 1 and body["next"] is None
    row = body["results"][0]
    assert row["makerspace"]["id"] == space.pk and row["makerspace"]["archived_at"]
    assert row["pairing_id"] == str(pairing.pk) and row["migration_id"] == str(pairing.migration_id)
    assert (row["state"], row["can_recover"], row["reopened_at"]) == ("migrated_out", True, None)


def test_the_receipt_is_the_one_from_the_switch_over_and_reading_changes_nothing(moved):
    actor, _space, _pairing, receipt, _peer = moved
    before, client = _state(), _client(actor)
    move = client.get(reverse(MOVES)).json()["results"][0]
    response = client.get(_move_receipt(move["id"]))
    assert response.status_code == 200 and response.data == {"receipt": receipt}
    assert move["receipt_id"] == receipt["payload"]["receipt_id"]
    assert client.get(_move_receipt(move["id"] + 999)).status_code == 404
    assert _state() == before
    assert AuditLog.objects.filter(action="tenant_migration.moves_read").count() == 1
    assert AuditLog.objects.filter(action="tenant_migration.receipt_read").count() == 1


def test_a_reopened_move_stays_as_history(moved):
    actor, space, pairing, _receipt, (target, key) = moved
    abort = signed_envelope(pairing, "target_abort", target, key)
    cutover.reopen_source(pairing=pairing, makerspace=space, receipt_envelope=abort, actor=actor)
    row = _client(actor).get(reverse(MOVES)).json()["results"][0]
    assert (row["state"], row["can_recover"]) == ("reopened", False) and row["reopened_at"]
    assert row["reopened_without_receipt"] is False


@pytest.mark.parametrize("forced", [True, False])
def test_a_reopened_move_no_longer_hands_out_its_switch_over_receipt(moved, forced):
    actor, space, pairing, _receipt, (target, key) = moved
    client, move = _client(actor), MigratedOutHandoff.objects.get()
    assert client.get(_move_receipt(move.pk)).status_code == 200
    if forced:
        cutover.reopen_source_without_receipt(pairing=pairing, makerspace=space, actor=actor)
    else:
        cutover.reopen_source(pairing=pairing, makerspace=space, actor=actor,
                              receipt_envelope=signed_envelope(pairing, "target_abort", target, key))
    refused = client.get(_move_receipt(move.pk))
    assert refused.status_code == 409 and refused.data["code"] == "receipt_withdrawn"
    assert "signature" not in str(refused.data)
    assert client.get(reverse(MOVES)).json()["results"][0]["reopened_without_receipt"] is forced


def test_the_new_server_gives_its_abort_receipt_again_even_without_the_import(settings):
    actor = superadmin("moves-target")
    pairing, _source, _key = target_pairing(actor)
    job = import_job(pairing)
    url = reverse("tenant-migration-target-receipt", args=(job.pk, pairing.pk))
    client = _client(actor)
    assert client.get(url).status_code == 404
    receipt = cutover.abort_target(pairing=pairing, import_job=job, actor=actor)
    job.delete()
    before = _state()
    assert client.get(url).data == {"receipt": receipt}
    assert client.get(reverse("tenant-migration-target-receipt", args=(uuid.uuid4(), pairing.pk))).status_code == 404
    assert _state() == before


def test_only_a_superadmin_reads_moves(moved):
    move = MigratedOutHandoff.objects.get()
    person = User.objects.create_user(username="moves-person", email="moves-person@example.test", password="pw")
    for url in (reverse(MOVES), _move_receipt(move.pk),
                reverse("tenant-migration-target-receipt", args=(uuid.uuid4(), uuid.uuid4()))):
        assert _client(person).get(url).status_code == 403


def test_moves_come_in_pages_of_24_newest_first(moved):
    actor, _space, pairing, _receipt, _peer = moved
    first = MigratedOutHandoff.objects.get()
    for index in range(24):
        space = Makerspace.objects.create(name=f"Old {index}", slug=f"moves-old-{index}")
        old = MigrationPairing.objects.create(**{
            **{f.attname: getattr(pairing, f.attname) for f in MigrationPairing._meta.concrete_fields},
            "id": uuid.uuid4(), "migration_id": uuid.uuid4(), "source_tenant_id": str(space.pk)})
        receipt = MigrationReceipt.objects.create(
            receipt_id=uuid.uuid4(), pairing=old, operation="source_cutover", migration_id=old.migration_id,
            source_tenant_id=old.source_tenant_id, archive_digest=old.archive_digest,
            source_deployment_id=old.source_deployment_id, target_deployment_id=old.target_deployment_id,
            signer_fingerprint=old.source_fingerprint, signature="s", issued_here=True)
        row = MigratedOutHandoff.objects.create(
            source_tenant=space, pairing=old, archive_digest=old.archive_digest,
            target_deployment_id=old.target_deployment_id, source_cutover_receipt=receipt)
        MigratedOutHandoff.objects.filter(pk=row.pk).update(migrated_out_at=timezone.now() - timedelta(days=index + 1))
    client = _client(actor)
    page = client.get(reverse(MOVES)).json()
    assert page["count"] == 25 and len(page["results"]) == 24 and page["results"][0]["id"] == first.pk
    assert len(client.get(reverse(MOVES), {"page": 2}).json()["results"]) == 1

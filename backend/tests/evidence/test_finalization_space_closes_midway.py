"""A space that is closed, paused or frozen while a photo is being put in its final place loses nothing: the final file
stays, the next try completes it, and it counts once against the space's storage."""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.evidence import storage
from apps.evidence.finalization import charge_storage_once, finalize_upload
from apps.evidence.models import EvidenceUploadFinalization
from apps.makerspaces.models import Makerspace
from apps.tenant_migration.gate_errors import SourceMigrationGateError
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from tests.closed_space_helpers import CLOSED, close
from tests.evidence.test_finalization_mutation_0120 import MAX, FakeStore, Status, _photo
from tests.write_admission_census.race import change_state

pytestmark = pytest.mark.django_db
STATES = (*CLOSED, "quiesced")


def _shut(space, how):
    change_state(space.pk, how) if how == "quiesced" else close(space, how)


def _reopen(space):
    Makerspace.objects.filter(pk=space.pk).update(archived_at=None, lifecycle_state="active")
    SourceMigrationGate.objects.filter(makerspace=space).delete()


def _world(monkeypatch, how):
    photo = _photo(f"fin-shut-{how}", f"evidence/fin-shut-{how}")
    return photo, FakeStore(monkeypatch, {storage.staging_key(photo.object_key): 400})


@pytest.mark.parametrize("how", STATES)
def test_a_closed_space_claims_nothing_and_asks_the_store_nothing(monkeypatch, how):
    photo, store = _world(monkeypatch, how)
    _shut(photo.makerspace, how)
    monkeypatch.setattr(storage, "validate_evidence_object", lambda key: pytest.fail("asked the store"))
    with pytest.raises((NotFound, SourceMigrationGateError)):
        finalize_upload(photo, MAX)
    assert not EvidenceUploadFinalization.objects.exists()
    assert store.copies == store.deleted == []


@pytest.mark.parametrize("how", STATES)
def test_a_photo_promoted_while_the_space_closes_is_completed_later_and_charged_once(monkeypatch, how):
    photo, store = _world(monkeypatch, how)
    space, copy = photo.makerspace, store.copy

    def copy_then_shut(source, target, **_more):
        copy(source, target)
        _shut(space, how)

    monkeypatch.setattr(storage, "copy_object", copy_then_shut)
    with pytest.raises((NotFound, SourceMigrationGateError)):
        finalize_upload(photo, MAX)
    state = EvidenceUploadFinalization.objects.get(evidence=photo)
    assert (state.status, state.quota_charged) == (Status.PROMOTING, False) and state.claim_token
    assert store.objects == {photo.object_key: 400}

    _reopen(space)
    EvidenceUploadFinalization.objects.filter(pk=state.pk).update(updated_at=timezone.now() - timedelta(days=1))
    result = finalize_upload(photo, MAX)
    for _again in range(2):
        charge_storage_once(photo, result.size)
    state.refresh_from_db()
    assert (state.status, state.claim_token, state.quota_charged, result.size) == (Status.FINALIZED, None, True, 400)
    assert Makerspace.objects.get(pk=space.pk).storage_bytes_used == 400
    assert len(store.copies) == 1 and store.objects == {photo.object_key: 400}


@pytest.mark.parametrize("how", STATES)
def test_the_first_error_is_the_answer_when_the_claim_cannot_be_released(monkeypatch, how):
    photo, _store = _world(monkeypatch, how)

    def store_fails(source, target, **_more):
        _shut(photo.makerspace, how)
        raise storage.StorageUnavailable("the store is away")

    monkeypatch.setattr(storage, "copy_object", store_fails)
    with pytest.raises(storage.StorageUnavailable):
        finalize_upload(photo, MAX)
    assert EvidenceUploadFinalization.objects.get(evidence=photo).status == Status.PROMOTING

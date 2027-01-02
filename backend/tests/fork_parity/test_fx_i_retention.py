from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.backup.models import DeploymentRecoveryState
from apps.evidence import finalization, services_retention as retention, storage
from apps.evidence.models import EvidenceObjectRetentionState, EvidencePhoto
from apps.evidence.retention_policy import object_candidates, update_policy
from apps.hardware_requests.models import HardwareRequest, PublicToolLoan, ReturnEvent
from apps.makerspaces.models import Makerspace
from apps.space_controls.models import SpaceControlState
from tests.evidence.test_object_retention import (
    client_for, make_manager, make_space, policy_url, preview_url,
)
from tests.tenant_migration import source_gate_helpers


pytestmark = pytest.mark.django_db


@pytest.fixture
def lab(settings, monkeypatch):
    settings.EVIDENCE_OBJECT_EXPIRY_ENABLED = True
    settings.EVIDENCE_OBJECT_RETENTION_DAYS = 30
    settings.STORAGE_PRESIGN_METHOD = "post"
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    space = make_space("fx-i-retention")
    actor = make_manager("fx-i-retention-manager", space)
    monkeypatch.setattr("apps.makerspaces.limits.is_self_host", lambda: False)
    return space, actor, timezone.now()


def photo(lab, *, days=40, kind=EvidencePhoto.EvidenceType.ISSUE, **fields):
    space, actor, now = lab
    with patch("django.utils.timezone.now", return_value=now - timedelta(days=days)):
        return EvidencePhoto.objects.create(
            makerspace=space, uploaded_by=actor, evidence_type=kind,
            object_key=f"evidence/{space.pk}/{uuid4().hex}.jpg", size_bytes=123, **fields,
        )


def metadata(evidence):
    return EvidencePhoto.objects.values().get(pk=evidence.pk)


def expiry(evidence):
    return AuditLog.objects.filter(
        makerspace=evidence.makerspace, action="evidence.object_expired",
        target_id=str(evidence.pk),
    )


@pytest.fixture
def object_store(monkeypatch):
    present, failures, calls = {}, set(), []

    def size(key):
        calls.append(("size", key))
        return present.get(key, 0)

    def delete(key):
        calls.append(("delete", key))
        if key in failures:
            raise storage.StorageUnavailable()
        return "deleted" if present.pop(key, None) is not None else "absent"

    monkeypatch.setattr(storage, "object_size", size)
    monkeypatch.setattr(storage, "delete_object_strict", delete)
    return present, failures, calls


def add_objects(lab, present, *rows):
    for row in rows:
        present[row.object_key] = row.size_bytes
        present[storage.staging_key(row.object_key)] = row.size_bytes
    Makerspace.objects.filter(pk=lab[0].pk).update(storage_bytes_used=sum(row.size_bytes for row in rows))


@pytest.mark.parametrize("via_patch", [True, False])
def test_extension_after_sweep_discovery_preserves_evidence(lab, object_store, monkeypatch, via_patch):
    space, actor, now = lab
    evidence = photo(lab)
    before = metadata(evidence)
    present, _, calls = object_store
    add_objects(lab, present, evidence)
    real_claim = retention._claim

    def extend_before_claim(evidence_id, *, now):
        assert evidence_id == evidence.pk
        if via_patch:
            response = client_for(actor).patch(policy_url(space), {"object_retention_days": 90}, format="json")
            assert response.status_code == 200 and response.data.get("code") is None, response.data
            assert response.data["effective_days"] == 90
        else:
            assert update_policy(space, actor, {"object_retention_days": 90})["effective_days"] == 90
        return real_claim(evidence_id, now=now)

    monkeypatch.setattr(retention, "_claim", extend_before_claim)
    result = retention.sweep_evidence_retention(now=now, batch_size=1)
    assert result["photos_eligible"] == 1
    assert result["photos_claimed"] == result["photos_expired"] == 0
    assert calls == []
    assert present == {evidence.object_key: 123, storage.staging_key(evidence.object_key): 123}
    assert not EvidenceObjectRetentionState.objects.filter(evidence=evidence).exists()
    assert not expiry(evidence).exists()
    assert metadata(evidence) == before
    space.refresh_from_db()
    assert space.storage_bytes_used == 123


def test_audit_uses_policy_at_claim_even_if_policy_changes_again(lab, object_store, monkeypatch):
    space, actor, now = lab
    evidence = photo(lab)
    present, _, _ = object_store
    add_objects(lab, present, evidence)
    real_claim = retention._claim

    def change_policy_around_claim(evidence_id, *, now):
        update_policy(space, actor, {"object_retention_days": 35})
        claim = real_claim(evidence_id, now=now)
        update_policy(space, actor, {"object_retention_days": 90})
        return claim

    monkeypatch.setattr(retention, "_claim", change_policy_around_claim)
    result = retention.sweep_evidence_retention(now=now, batch_size=1)
    assert result["photos_expired"] == 1
    assert present == {}
    assert expiry(evidence).get().meta["policy_days"] == 35
    assert expiry(evidence).get().meta["cutoff"] == (now - timedelta(days=35)).isoformat()


def test_retry_after_partial_delete_rechecks_policy_and_holds_attachment_fence(lab, object_store, monkeypatch):
    space, actor, now = lab
    evidence = photo(lab, consumption_state=EvidencePhoto.ConsumptionState.UNCONSUMED)  # its file may still be the staged one
    before = metadata(evidence)
    present, failures, calls = object_store
    monkeypatch.setattr(storage, "object_exists", lambda key: key in present)
    add_objects(lab, present, evidence)
    staged = storage.staging_key(evidence.object_key)
    failures.add(staged)

    result = retention.sweep_evidence_retention(now=now, batch_size=1)
    assert result["photos_failed"] == 1
    assert present == {staged: 123}
    update_policy(space, actor, {"object_retention_days": 90})
    calls.clear()
    failures.clear()
    assert retention._claim(evidence.pk, now=now) is None
    state = EvidenceObjectRetentionState.objects.get(evidence=evidence)
    assert state.status == "expiring" and state.claim_token is None and state.last_error
    with transaction.atomic():
        assert finalization.lock_evidence_for_attachment(evidence.pk) is False
    assert calls == []
    # Decision 2284: the longer policy keeps the photo, so the next sweep ends the started expiry and deletes nothing.
    assert retention.sweep_evidence_retention(now=now, batch_size=1)["photos_claimed"] == 0
    assert not EvidenceObjectRetentionState.objects.filter(evidence=evidence).exists()
    assert AuditLog.objects.filter(action="evidence.receipt_expiry_cancelled", target_id=str(evidence.pk)).count() == 1
    with transaction.atomic():
        assert finalization.lock_evidence_for_attachment(evidence.pk) is not False
    assert not [call for call in calls if call[0] == "delete"]
    assert present == {staged: 123}
    assert not expiry(evidence).exists()
    space.refresh_from_db()
    assert space.storage_bytes_used == 123

    update_policy(space, actor, {"object_retention_days": 35})
    assert retention.sweep_evidence_retention(now=now, batch_size=1)["photos_expired"] == 1
    assert expiry(evidence).get().meta["policy_days"] == 35
    assert expiry(evidence).get().meta["cutoff"] == (now - timedelta(days=35)).isoformat()
    assert present == {}
    assert metadata(evidence) == before


@pytest.mark.parametrize("failure_part", ["final", "staging"])
def test_expiry_moves_past_a_full_batch_of_permanent_failures(lab, object_store, failure_part):
    _, _, now = lab
    present, failures, calls = object_store
    rows = [photo(lab) for _ in range(4)]
    before = [metadata(row) for row in rows]
    add_objects(lab, present, *rows)
    failed, good = rows[:2], rows[2:]
    failures.update(
        row.object_key if failure_part == "final" else storage.staging_key(row.object_key)
        for row in failed
    )
    first = retention.sweep_evidence_retention(now=now, batch_size=2)
    assert (first["photos_claimed"], first["photos_failed"], first["photos_expired"]) == (2, 2, 0)
    assert first["continuation_required"] is True
    calls.clear()
    second = retention.sweep_evidence_retention(now=now, batch_size=2)
    assert (second["photos_claimed"], second["photos_failed"], second["photos_expired"]) == (2, 0, 2)
    assert second["continuation_required"] is True
    assert {key for operation, key in calls if operation == "delete"} == {
        key for row in good for key in (row.object_key, storage.staging_key(row.object_key))
    }
    assert [expiry(row).count() for row in rows] == [0, 0, 1, 1]
    third = retention.sweep_evidence_retention(now=now, batch_size=2)
    assert (third["photos_claimed"], third["photos_failed"], third["photos_expired"]) == (2, 2, 0)
    assert third["continuation_required"] is False
    assert [metadata(row) for row in rows] == before


def test_expiry_sorts_untried_then_oldest_attempt_with_stable_ties(lab, object_store):
    space, _, now = lab
    rows = [photo(lab), photo(lab), photo(lab, days=41), photo(lab), photo(lab)]
    present, failures, _ = object_store
    add_objects(lab, present, *rows)
    for row, hours in ((rows[0], 1), (rows[1], 3), (rows[2], 3), (rows[3], 3)):
        with patch("django.utils.timezone.now", return_value=now - timedelta(hours=hours)):
            EvidenceObjectRetentionState.objects.create(evidence=row, last_error="earlier attempt")
    candidates, _, _ = object_candidates(space, as_of=now)
    assert list(candidates.values_list("pk", flat=True)) == [rows[i].pk for i in [4, 2, 1, 3, 0]]
    failures.add(rows[2].object_key)
    assert retention.sweep_evidence_retention(now=now, batch_size=2)["photos_failed"] == 1
    assert retention.sweep_evidence_retention(now=now, batch_size=1)["photos_expired"] == 1
    assert expiry(rows[1]).count() == 1


def test_primary_key_pages_defer_recent_failures_until_backoff_elapses(lab):
    space, _, now = lab
    recent, untried, older = photo(lab), photo(lab), photo(lab)
    EvidenceObjectRetentionState.objects.create(evidence=recent, last_error="unavailable")
    with patch("django.utils.timezone.now", return_value=now - timedelta(hours=13)):
        EvidenceObjectRetentionState.objects.create(evidence=older, last_error="unavailable")
    candidates, _, _ = object_candidates(space, as_of=now, pk_cursor=True)
    assert list(candidates.values_list("pk", flat=True)) == [untried.pk, older.pk]
    with patch("django.utils.timezone.now", return_value=now + timedelta(hours=13)):
        retried, _, _ = object_candidates(space, as_of=now, pk_cursor=True)
    assert list(retried.values_list("pk", flat=True)) == [recent.pk, untried.pk, older.pk]


@pytest.mark.parametrize("batch", [0, -40])
def test_nonpositive_batch_stays_bounded(lab, object_store, batch):
    rows = [photo(lab), photo(lab)]
    add_objects(lab, object_store[0], *rows)
    result = retention.sweep_evidence_retention(now=lab[2], batch_size=batch)
    assert result["photos_claimed"] == result["photos_expired"] == 1
    assert result["continuation_required"] is True
    assert [expiry(row).count() for row in rows] == [1, 0]


@pytest.mark.parametrize("fence", ["promotion", "claim", "source", "recovery"])
def test_retention_preserves_existing_fences(lab, object_store, fence):
    space, actor, now = lab
    evidence = photo(lab)
    if fence == "promotion":
        assert finalization._claim(evidence.pk)[0] is not None
    elif fence == "claim":
        assert retention._claim(evidence.pk, now=now) is not None
    elif fence == "source":
        source_gate_helpers.close_gate(space, actor)
    else:
        DeploymentRecoveryState.objects.filter(pk=1).update(mode=DeploymentRecoveryState.Mode.QUIESCED)
    result = retention.sweep_evidence_retention(now=now, batch_size=1)
    assert result["photos_claimed"] == result["photos_expired"] == 0
    assert object_store[2] == []
    assert EvidenceObjectRetentionState.objects.filter(evidence=evidence).exists() == (fence == "claim")


def test_retention_preview_is_allowed_in_a_read_only_space(lab):
    space, actor, _ = lab
    SpaceControlState.objects.create(
        makerspace=space, read_only_at=timezone.now(),
        read_only_source=SpaceControlState.ReadOnlySource.MANUAL,
    )
    client = client_for(actor)
    response = client.post(preview_url(space), {"limit": 1}, format="json")
    assert response.status_code == 200 and response.data.get("code") is None, response.data
    assert response.data["object_candidates"] == 0
    response = client.patch(policy_url(space), {"object_retention_days": 90}, format="json")
    assert response.status_code == 423 and response.data["code"] == "space_read_only", response.data


@pytest.mark.parametrize("direct", [True, False])
def test_issue_and_partial_return_photos_keep_the_full_window_after_closure(lab, object_store, direct):
    space, actor, now = lab
    issue = photo(lab)
    returned = photo(lab, days=36, kind=EvidencePhoto.EvidenceType.RETURN)
    present, _, calls = object_store
    add_objects(lab, present, issue, returned)
    request = HardwareRequest.objects.create(
        makerspace=space, requester=actor, status=HardwareRequest.Status.PARTIALLY_RETURNED,
        requester_username=actor.username, issue_evidence=issue,
    )
    ReturnEvent.objects.create(makerspace=space, request=request, actor=actor, evidence=returned, remark="Part returned")
    loan = None
    if direct:
        loan = PublicToolLoan.objects.create(
            makerspace=space, request=request, requester=actor, source=PublicToolLoan.Source.ADMIN_DIRECT,
            target_type="direct", target_id=request.pk,
        )

    assert retention.sweep_evidence_retention(now=now, batch_size=2)["photos_eligible"] == 0
    assert calls == []
    HardwareRequest.objects.filter(pk=request.pk).update(status=HardwareRequest.Status.RETURNED, closed_at=now)
    if loan:
        PublicToolLoan.objects.filter(pk=loan.pk).update(status=PublicToolLoan.Status.RETURNED, returned_at=now)
    assert retention.sweep_evidence_retention(now=now + timedelta(days=29), batch_size=2)["photos_eligible"] == 0
    assert calls == []
    result = retention.sweep_evidence_retention(now=now + timedelta(days=31), batch_size=2)
    assert result["photos_claimed"] == result["photos_expired"] == 2
    assert EvidencePhoto.objects.filter(pk__in=[issue.pk, returned.pk]).count() == 2
    assert present == {}

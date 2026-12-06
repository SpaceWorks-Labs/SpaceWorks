"""CX9 WP1: private staging fallback, terminal reads, and failed presign rollback."""
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.evidence.models import EvidenceObjectRetentionState
from apps.evidence.storage import StorageUnavailable, staging_key
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_lending, pytest.mark.area_evidence_uploads]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("final_exists", [False, True])
def test_private_read_signs_only_the_existing_exact_key_and_audits_once(native, final_exists, monkeypatch):
    space, client, actor, _, photo, _ = handout_world(native, monkeypatch)
    head = Mock(side_effect=lambda key: final_exists or key == staging_key(photo.object_key))
    signer = Mock(return_value="https://storage.invalid/private-photo")
    monkeypatch.setattr("apps.evidence.views.object_exists", head)
    monkeypatch.setattr("apps.evidence.views.presigned_get_url", signer)
    before = dict(type(photo).objects.filter(pk=photo.pk).values().get())
    baseline = AuditLog.objects.count()
    response = client.get(f"/api/v1/admin/evidence/{photo.pk}")
    assert response_pair(response) == (200, None)
    assert response.data["url"] == "https://storage.invalid/private-photo"
    assert [call.args for call in head.call_args_list] == (
        [(photo.object_key,)] if final_exists else [(photo.object_key,), (staging_key(photo.object_key),)])
    signer.assert_called_once_with(photo.object_key if final_exists else staging_key(photo.object_key))
    entry = AuditLog.objects.order_by("pk")[baseline:].get()
    assert (entry.action, entry.actor_id, entry.target_id) == ("evidence.viewed", actor.pk, str(photo.pk))
    assert type(photo).objects.filter(pk=photo.pk).values().get() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("state,status,code", [("expired", 410, "evidence_expired"),
                                               ("cleaning", 409, "evidence_cleanup_in_progress")])
def test_terminal_private_read_never_probes_or_signs_either_key(native, state, status, code, monkeypatch):
    _, client, _, _, photo, _ = handout_world(native, monkeypatch)
    EvidenceObjectRetentionState.objects.create(evidence=photo,
        status=state, object_expired_at=timezone.now() if state == "expired" else None)
    head, signer = Mock(), Mock()
    monkeypatch.setattr("apps.evidence.views.object_exists", head)
    monkeypatch.setattr("apps.evidence.views.presigned_get_url", signer)
    before = snapshot()
    with no_domain_writes():
        response = client.get(f"/api/v1/admin/evidence/{photo.pk}")
    assert response_pair(response) == (status, code)
    head.assert_not_called()
    signer.assert_not_called()
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_failed_presign_rolls_back_photo_reservation_and_audit(native, monkeypatch):
    space, client, _, _, _, _ = handout_world(native, monkeypatch)
    signer = Mock(side_effect=StorageUnavailable("storage offline"))
    monkeypatch.setattr("apps.evidence.services_upload.presigned_upload", signer)
    before = snapshot()
    response = client.post(f"/api/v1/admin/makerspaces/{space.pk}/uploads/evidence-url",
        {"evidence_type": "issue", "content_type": "image/png", "size": 77}, format="json")
    assert response_pair(response) == (503, "storage_unavailable")
    assert signer.call_count == 1
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("slug", ["space_manager", "inventory_manager", "machine_manager", "event_manager",
    "booking_manager", "handover", "technician", "shop_manager", "fundraising", "member"])
def test_private_evidence_read_checks_each_role_before_any_storage_call(native, slug, monkeypatch):
    from tests.fixed_roles.helpers import staff_account
    from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
    space, _, _, _, photo, _ = handout_world(native, monkeypatch)
    actor = staff_account(space, "wp1-evidence-reader", slug)
    client = role_client(actor, space, native, slug == "member")
    head, signer = Mock(return_value=True), Mock(return_value="https://storage.invalid/private-photo")
    monkeypatch.setattr("apps.evidence.views.object_exists", head)
    monkeypatch.setattr("apps.evidence.views.presigned_get_url", signer)
    before, audits = snapshot(), AuditLog.objects.count()
    if slug not in {"space_manager", "inventory_manager", "handover"}:
        with no_domain_writes():
            response = client.get(f"/api/v1/admin/evidence/{photo.pk}")
        # 593: local staff with standing but without upload_evidence get 403; a member has no standing (web 404).
        expected = (404, "not_found") if slug == "member" and not native else (403, "permission_denied")
        assert response_pair(response) == expected
        head.assert_not_called()
        signer.assert_not_called()
        assert snapshot() == before
    else:
        response = client.get(f"/api/v1/admin/evidence/{photo.pk}")
        assert response_pair(response) == (200, None)
        assert response.data["url"] == "https://storage.invalid/private-photo"
        head.assert_called_once_with(photo.object_key)
        signer.assert_called_once_with(photo.object_key)
        audit = AuditLog.objects.order_by("pk")[audits:].get()
        assert (audit.action, audit.actor_id, audit.target_id) == ("evidence.viewed", actor.pk, str(photo.pk))

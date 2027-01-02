"""Resolver census: every evidence-admin method against every built-in role.

The case keys are reviewed expectations, not the source of enumeration. A new
URL or method fails the equality guard before it can escape the role matrix.
"""
import pytest
from django.urls import reverse
from unittest.mock import Mock

from apps.audit.models import AuditLog
from apps.evidence import urls
from apps.evidence.models import EvidencePhoto, EvidenceRetentionPolicy
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.modules.switch_matrix_helpers import _methods
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.operations.route_support_cx11b_g4 import send, snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_evidence_uploads]
CASES = {
    ("evidence-upload-url", "POST"): ("upload", 201, "evidence.upload_url_issued"),
    ("evidence-detail", "GET"): ("read", 200, "evidence.viewed"),
    ("evidence-retention-policy", "GET"): ("policy", 200, None),
    ("evidence-retention-policy", "PATCH"): ("update", 200, "evidence.retention_policy_updated"),
    ("evidence-retention-preview", "POST"): ("preview", 200, None),
}
OPERATIONS = tuple((entry.name, method) for entry in urls.urlpatterns
                   for method in sorted(_methods(entry.callback)))
UPLOAD_ROLES = {"space_manager", "inventory_manager", "handover"}


def test_every_resolved_evidence_method_has_an_authority_case():
    assert set(OPERATIONS) == set(CASES)
    assert len(OPERATIONS) == len(CASES)


def operation(client, space, photo, case):
    name, method = case
    kind, _, _ = CASES[case]
    url = reverse("evidence_admin:" + name, args=[photo.pk if kind == "read" else space.pk])
    body = ({"evidence_type": "issue", "content_type": "image/png", "size": 77}
            if kind == "upload" else {"object_retention_days": 90}
            if kind == "update" else {"limit": 1} if kind == "preview" else {})
    return send(client, method, url, body)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("role", ROLE_CATALOG, ids=lambda role: role.slug)
@pytest.mark.parametrize("case", OPERATIONS, ids=lambda case: ":".join(case))
def test_each_evidence_method_has_exact_role_and_effect(native, role, case, monkeypatch):
    space, _, _, _, photo, _ = handout_world(native, monkeypatch)
    actor = staff_account(space, "r3b-evidence-role", role.slug)
    client = role_client(actor, space, native, role.slug == "member")
    head, sign = Mock(return_value=True), Mock(return_value="https://storage.test/private")
    presign = Mock(return_value={"url": "https://storage.test/staging", "fields": {}})
    monkeypatch.setattr("apps.evidence.views.object_exists", head)
    monkeypatch.setattr("apps.evidence.views.presigned_get_url", sign)
    monkeypatch.setattr("apps.evidence.services_upload.presigned_upload", presign)
    kind, status, action = CASES[case]
    permitted = role.slug in UPLOAD_ROLES if kind in {"upload", "read"} else role.slug == "space_manager"
    before, audits = snapshot(), AuditLog.objects.count()
    response = operation(client, space, photo, case)
    if not permitted:
        # Decision 593 gives local staff 403. A browser member has no staff standing.
        expected = ((404, "not_found") if kind == "read" and not native and role.slug == "member"
                    else (403, "permission_denied"))
        assert response_pair(response) == expected
        assert snapshot() == before
        head.assert_not_called()
        sign.assert_not_called()
        presign.assert_not_called()
        return
    assert response_pair(response) == (status, None)
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ([action] if action else [])
    if kind == "upload":
        created = EvidencePhoto.objects.get(pk=response.data["evidence_id"])
        assert (created.makerspace_id, created.uploaded_by_id, created.size_bytes,
                created.consumption_state) == (space.pk, actor.pk, 77, "unconsumed")
        presign.assert_called_once_with(created.object_key, "image/png", max_bytes=77, exact_bytes=77)
    elif kind == "read":
        assert response.data["url"] == "https://storage.test/private"
        head.assert_called_once_with(photo.object_key)
        sign.assert_called_once_with(photo.object_key)
    elif kind == "update":
        assert EvidenceRetentionPolicy.objects.get(makerspace=space).object_retention_days == 90
        assert (response.data["override_days"], response.data["effective_days"]) == (90, 90)
    elif kind == "preview":
        assert (response.data["object_candidates"], response.data["candidate_bytes"],
                response.data["has_more"]) == (0, 0, False)
        assert snapshot() == before
    else:
        assert response.data["makerspace_id"] == space.pk
        assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("case", OPERATIONS, ids=lambda case: ":".join(case))
def test_every_evidence_method_conceals_foreign_tenant_before_storage(native, case, monkeypatch):
    from tests.modules.switch_matrix_helpers import live_space, MODULE_KEYS
    from tests.modules.switch_matrix_object_helpers import client_for
    space, _, _, _, photo, _ = handout_world(native, monkeypatch)
    foreign = live_space("r3b-evidence-foreign", MODULE_KEYS)
    actor = staff_account(foreign, "r3b-evidence-outsider", "space_manager")
    client = client_for(actor, foreign, native)
    head, sign, presign = Mock(), Mock(), Mock()
    monkeypatch.setattr("apps.evidence.views.object_exists", head)
    monkeypatch.setattr("apps.evidence.views.presigned_get_url", sign)
    monkeypatch.setattr("apps.evidence.services_upload.presigned_upload", presign)
    before = snapshot()
    response = operation(client, space, photo, case)
    assert response_pair(response) == ((403, "permission_denied") if native else (404, "not_found"))
    assert snapshot() == before
    head.assert_not_called()
    sign.assert_not_called()
    presign.assert_not_called()


@pytest.mark.parametrize("case", OPERATIONS, ids=lambda case: ":".join(case))
def test_every_evidence_method_requires_authentication_before_storage(case, monkeypatch):
    from rest_framework.test import APIClient
    space, _, _, _, photo, _ = handout_world(False, monkeypatch)
    head, sign, presign = Mock(), Mock(), Mock()
    monkeypatch.setattr("apps.evidence.views.object_exists", head)
    monkeypatch.setattr("apps.evidence.views.presigned_get_url", sign)
    monkeypatch.setattr("apps.evidence.services_upload.presigned_upload", presign)
    before = snapshot()
    response = operation(APIClient(), space, photo, case)
    assert response_pair(response) == (401, "not_authenticated")
    assert snapshot() == before
    head.assert_not_called()
    sign.assert_not_called()
    presign.assert_not_called()


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("case", OPERATIONS, ids=lambda case: ":".join(case))
@pytest.mark.parametrize("status", ["restricted", "suspended"])
def test_every_evidence_method_checks_active_status_before_storage(native, case, status, monkeypatch):
    space, _, _, _, photo, _ = handout_world(native, monkeypatch)
    actor = staff_account(space, "r3b-evidence-status", "space_manager")
    client = role_client(actor, space, native)
    actor.access_status = status
    actor.save(update_fields=["access_status"])
    head, sign, presign = Mock(), Mock(), Mock()
    monkeypatch.setattr("apps.evidence.views.object_exists", head)
    monkeypatch.setattr("apps.evidence.views.presigned_get_url", sign)
    monkeypatch.setattr("apps.evidence.services_upload.presigned_upload", presign)
    before = snapshot()
    response = operation(client, space, photo, case)
    assert response_pair(response) == ((401, "account_" + status) if native else (403, "permission_denied"))
    assert snapshot() == before
    head.assert_not_called()
    sign.assert_not_called()
    presign.assert_not_called()

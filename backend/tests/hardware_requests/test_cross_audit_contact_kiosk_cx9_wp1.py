"""CX9 WP1: exact contact proof expiry/replay and invalidated kiosk credentials."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.models import EmailVerificationChallenge
from apps.accounts.services_registration import _digest
from apps.audit.models import AuditLog
from apps.hardware_requests.contact_verification import check_code, consume_code, email_key
from apps.makerspaces.anonymous_requesters import get_or_create_anonymous_requester
from tests.makerspaces.station_support_cx11b_g4 import station_world
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import snapshot
from tests.return_helpers import make_space
from apps.accounts.constants import INVALID_VERIFICATION_CODE

pytestmark = [pytest.mark.django_db, pytest.mark.area_lending, pytest.mark.area_guest_handover,
              pytest.mark.area_request_workflow]


@pytest.mark.parametrize("offset,valid", [(-1, False), (0, False), (1, True)])
def test_contact_proof_expiry_is_exclusive_and_preview_does_not_spend(offset, valid, monkeypatch):
    space = make_space("wp1-contact-boundary")
    principal = get_or_create_anonymous_requester(space)
    now = timezone.now()
    monkeypatch.setattr("apps.hardware_requests.contact_verification.timezone.now", lambda: now)
    email = "borrower@example.test"
    proof = EmailVerificationChallenge.objects.create(user=principal, email=email_key(space, email),
        code_digest=_digest("123456"), expires_at=now + timedelta(microseconds=offset), last_sent_at=now)
    baseline = AuditLog.objects.count()
    if valid:
        assert check_code(space, email, "123456").pk == proof.pk
        proof.refresh_from_db()
        assert (proof.consumed_at, proof.failed_attempts) == (None, 0)
        assert AuditLog.objects.count() == baseline
        assert consume_code(space, email, "123456").pk == proof.pk
        proof.refresh_from_db()
        assert proof.consumed_at == now
    with pytest.raises(ValidationError) as caught:
        consume_code(space, email, "123456")
    assert caught.value.status_code == 400
    assert caught.value.detail == {"email_code": INVALID_VERIFICATION_CODE}
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[baseline:]) == ["request.contact_code_failed"]
    proof.refresh_from_db()
    assert proof.failed_attempts == 0


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_kiosk_pin_rotation_invalidates_old_cookie_and_lease_without_handover_writes(native, settings):
    from apps.makerspaces.kiosk_station_services import rotate
    w = station_world(native, settings)
    original_token = w.credential.public_token
    new_credential, _ = rotate(w.station, actor=w.user)
    assert new_credential.version == w.credential.version + 1
    assert new_credential.public_token == original_token
    w.lease.refresh_from_db()
    assert w.lease.revoked_at is not None
    before = snapshot()
    url = reverse("kiosk-station-command-online", kwargs={"public_token": original_token})
    with no_domain_writes():
        response = w.client.post(url, {"version": 1, "kind": "assign_box", "payload": {
            "request_id": w.request.pk, "box_code": w.box.code}}, format="json", **w.headers)
    assert response_pair(response) == (403, "permission_denied")
    assert snapshot() == before

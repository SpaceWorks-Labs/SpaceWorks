"""Programme staff photo presigns retain real reservations and signed size binding."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.evidence import storage
from apps.makerspaces.models import Makerspace, StorageQuotaReservation
from apps.storage_capabilities import presigning
from tests.cloud.storage.test_contracts import contract
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("key,status,code", [("upload_bytes", 400, "upload_limit"),
    ("storage", 400, "limit_reached"), ("storage_public_images_bytes", 409, "storage_public_images_bytes_quota_reached")])
def test_programme_staff_presign_last_bytes_then_exact_refusal_before_signing(native, key, status, code, settings, monkeypatch):
    settings.MANAGED_PLANS_ENABLED = False
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    settings.SPACEWORKS_DEPLOYMENT_MODE = "host"
    settings.STORAGE_CAPABILITIES_FILE = "wp4-proven-put-contract"
    settings.STORAGE_PRESIGN_METHOD = "auto"
    provider = Mock(meta=SimpleNamespace(endpoint_url="https://storage.test"))
    provider.generate_presigned_url.return_value = "https://storage.test/put"
    capabilities = contract(max_object_bytes=8)
    monkeypatch.setattr(presigning, "capabilities_for", lambda *a, **kw: capabilities)
    monkeypatch.setattr(presigning, "verified_state", lambda *a: SimpleNamespace(facts={"presign_methods": ["put"]}))
    monkeypatch.setattr(storage, "_client", lambda: provider)
    monkeypatch.setattr(storage, "_public_client", lambda: provider)
    space, client, _, rows = world(native)
    space.resource_limit_overrides = {key: 8}
    space.save(update_fields=["resource_limit_overrides"])
    card = rows["programme_card"]
    url = reverse("admin-id-programme-card-photo", kwargs={"pk": card.pk})
    response = client.post(url, {"content_type": "image/png", "size": 4}, format="json")
    assert response.status_code == 201
    assert response.data["method"] == "PUT"
    assert response.data["headers"] == {"Content-Type": "image/png", "Content-Length": "4"}
    reservation = StorageQuotaReservation.objects.get(object_key=response.data["object_key"])
    assert (reservation.size_bytes, reservation.converted, reservation.released) == (4, False, False)
    assert reservation.staging_key == "staging/" + response.data["object_key"]
    provider.generate_presigned_url.assert_called_once_with("put_object", Params={
        "Bucket": settings.AWS_STORAGE_BUCKET_NAME, "Key": reservation.staging_key,
        "ContentType": "image/png", "ContentLength": 4}, ExpiresIn=settings.EVIDENCE_URL_TTL_SECONDS)
    before = (list(StorageQuotaReservation.objects.order_by("pk").values()),
              type(card).objects.filter(pk=card.pk).values().get(), AuditLog.objects.count())
    provider.reset_mock()
    # The file ceiling uses max+1; aggregate ceilings add five to the four
    # reserved bytes. Actual committed storage is still zero.
    refused = client.post(url, {"content_type": "image/png", "size": 9 if key == "upload_bytes" else 5}, format="json")
    assert refused.status_code == status
    assert refused.data["code"] == code
    assert (list(StorageQuotaReservation.objects.order_by("pk").values()),
            type(card).objects.filter(pk=card.pk).values().get(), AuditLog.objects.count()) == before
    provider.generate_presigned_url.assert_not_called()
    provider.generate_presigned_post.assert_not_called()
    last = client.post(url, {"content_type": "image/png", "size": 8 if key == "upload_bytes" else 4}, format="json")
    assert last.status_code == 201
    assert last.data["object_key"] != response.data["object_key"]
    assert list(StorageQuotaReservation.objects.filter(makerspace=space).order_by("pk").values_list(
        "size_bytes", flat=True)) == ([4, 8] if key == "upload_bytes" else [4, 4])
    assert Makerspace.objects.get(pk=space.pk).storage_bytes_used == 0

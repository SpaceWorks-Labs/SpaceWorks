import pytest

from apps.audit.models import AuditLog
from apps.inventory import public_image_storage as storage
from tests.events.test_cover_reservations_cx7_r1 import png, world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("kind", ["event", "series"])
@pytest.mark.parametrize("problem", ["empty", "too_large"])
def test_refused_cover_finalize_preserves_concurrently_promoted_image(
    kind, problem, settings, monkeypatch,
):
    space, owner, api, url, key, action, objects = world(kind, settings, monkeypatch)
    settings.PUBLIC_IMAGE_MAX_BYTES = 1024
    staged = (settings.PUBLIC_IMAGE_BUCKET, storage.staging_key(key))
    final = (settings.PUBLIC_IMAGE_BUCKET, key)
    payload = png()
    bad_upload = b"" if problem == "empty" else b"x" * (settings.PUBLIC_IMAGE_MAX_BYTES + 1)
    objects.values[staged] = (bad_upload, "image/png")
    finalize = storage.finalize_upload

    def finalize_with_competing_upload(object_key):
        refused = finalize(object_key)
        assert refused.status == problem
        # Complete the other promotion before the losing PUT can act on its stale result.
        objects.values[staged] = (payload, "image/png")
        assert finalize(object_key) == storage.FinalizeResult("ok", len(payload))
        return refused

    with monkeypatch.context() as patches:
        patches.setattr(storage, "finalize_upload", finalize_with_competing_upload)
        refused = api.put(url, {"object_key": key}, format="json")

    assert (refused.status_code, refused.data["object_key"][0].code) == (400, "invalid")
    assert objects.values[final] == (payload, "image/png")
    assert final not in objects.deletions
    assert AuditLog.objects.filter(makerspace=space, action=action).count() == 0

    attached = api.put(url, {"object_key": key}, format="json")
    assert attached.status_code == 200, attached.data
    owner.refresh_from_db()
    space.refresh_from_db()
    data, mime = objects.values[settings.PUBLIC_IMAGE_BUCKET, owner.image_key]
    assert mime == "image/webp"
    assert space.storage_bytes_used == len(data)
    assert AuditLog.objects.filter(makerspace=space, action=action).count() == 1

"""Both public-image backends stage, validate, freeze and size the winning bytes."""
from types import SimpleNamespace

import pytest
from botocore.exceptions import ClientError

from apps.bookings import storage as bookings
from apps.evidence.storage import StorageUnavailable
from apps.inventory import public_image_storage as shared
from apps.makerspaces.models_storage_reservations import StorageQuotaReservation
from .conftest import png


@pytest.fixture(params=[bookings, shared], ids=["booking-gallery-and-cover", "shared-public-images"])
def storage(request):
    return request.param


@pytest.fixture
def signed_image_store(image_store, settings):
    """Model the full host's S3 metadata and exact-key cover cleanup."""
    settings.SPACEWORKS_DEPLOYMENT_MODE = "host"
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    settings.STORAGE_CAPABILITIES_FILE = ""
    image_store.meta = SimpleNamespace(endpoint_url="https://objects.example.test", region_name="us-east-1")

    def head_object(*, Bucket, Key):
        assert Bucket == settings.PUBLIC_IMAGE_BUCKET
        if Key not in image_store.objects:
            raise ClientError({"Error": {"Code": "404"},
                               "ResponseMetadata": {"HTTPStatusCode": 404}}, "HeadObject")
        data, mime = image_store.objects[Key]
        return {"ContentLength": len(data), "ContentType": mime}

    def list_object_versions(*, Bucket, Prefix, MaxKeys):
        assert Bucket == settings.PUBLIC_IMAGE_BUCKET
        versions = [{"Key": key, "VersionId": "null", "Size": len(data)}
                    for key, (data, _) in image_store.objects.items() if key.startswith(Prefix)]
        assert len(versions) <= MaxKeys
        return {"Versions": versions, "IsTruncated": False}

    def delete_objects(*, Bucket, Delete):
        assert Bucket == settings.PUBLIC_IMAGE_BUCKET
        for item in Delete["Objects"]:
            assert item["VersionId"] == "null"
            image_store.objects.pop(item["Key"], None)
        return {}

    put = image_store.put_object

    def put_object(*, Bucket, Key, Body, ContentType, IfNoneMatch):
        assert Bucket == settings.PUBLIC_IMAGE_BUCKET and IfNoneMatch == "*"
        return put(Bucket=Bucket, Key=Key, Body=Body, ContentType=ContentType, IfNoneMatch=IfNoneMatch)

    image_store.head_object = head_object
    image_store.list_object_versions = list_object_versions
    image_store.delete_objects = delete_objects
    image_store.put_object = put_object
    return image_store


@pytest.mark.django_db
def test_presign_is_bound_to_staging_mime_and_post_size(storage, signed_image_store, presign_mode, settings, world):
    key = f"event/{world.space.pk}/a.png"
    staged = f"staging/public-images/{key}"
    bucket = settings.AWS_STORAGE_BUCKET_NAME
    # Decisions 540 and 1260: legacy POST reserves the ceiling, while PUT signs a declared length.
    if presign_mode == "post":
        maximum = settings.PUBLIC_IMAGE_MAX_BYTES
        upload = storage.presigned_upload(key, "image/png")
        assert signed_image_store.signed == [{
            "Bucket": bucket, "Key": staged, "Fields": {"Content-Type": "image/png"},
            "Conditions": [{"Content-Type": "image/png"}, ["content-length-range", 1, maximum]],
            "ExpiresIn": settings.PUBLIC_IMAGE_URL_TTL_SECONDS,
        }]
        assert upload["fields"] == {"key": staged, "Content-Type": "image/png"}
    else:
        maximum = len(png())
        upload = storage.presigned_upload(key, "image/png", exact_bytes=maximum)
        assert signed_image_store.signed == [{
            "Bucket": bucket, "Key": staged, "ContentType": "image/png", "ContentLength": maximum,
        }]
        assert upload["method"] == "PUT"
        assert upload["headers"] == {"Content-Type": "image/png", "Content-Length": str(maximum)}
    reservation = StorageQuotaReservation.objects.get(makerspace=world.space, object_key=key)
    assert (reservation.bucket, reservation.final_bucket, reservation.staging_key) == (
        bucket, settings.PUBLIC_IMAGE_BUCKET, staged,
    )
    assert (reservation.kind, reservation.size_bytes, reservation.converted) == ("public_image", maximum, False)


def test_replayed_presign_cannot_change_final_bytes_or_size(storage, image_store):
    key = "event/1/frozen.png"
    data = png()
    image_store.objects[storage.staging_key(key)] = (data, "image/png")
    result = storage.finalize_upload(key)
    assert result.status == "ok" and result.size == len(data)
    assert storage.staging_key(key) not in image_store.objects
    image_store.objects[storage.staging_key(key)] = (png("blue") + b"extra", "image/png")
    assert storage.finalize_upload(key) == result
    assert image_store.objects[key] == (data, "image/png")
    assert image_store.writes == [key]


@pytest.mark.parametrize("payload,mime,status", [
    (b"", "image/png", "empty"), (b"x" * 1025, "image/png", "too_large"),
    (b"not an image", "image/png", "invalid_image"),
    (png(), "image/jpeg", "invalid_image"), (png(), "application/octet-stream", "invalid_image"),
])
def test_invalid_staging_is_never_promoted(storage, image_store, payload, mime, status):
    key = "member/1/bad.png"
    image_store.objects[storage.staging_key(key)] = (payload, mime)
    assert storage.finalize_upload(key).status == status
    assert key not in image_store.objects and not image_store.writes


def test_missing_upload_is_refused(storage, image_store):
    assert storage.finalize_upload("member/1/missing.png").status == "missing"


def test_extension_must_match_sniffed_type(storage, image_store):
    key = "member/1/wrong.jpg"
    image_store.objects[storage.staging_key(key)] = (png(), "image/png")
    assert storage.finalize_upload(key).status == "invalid_image"
    assert key not in image_store.objects


def test_staging_replaced_during_promotion_uses_validated_snapshot(storage, image_store):
    key = "member/1/race.png"
    original = png()
    image_store.objects[storage.staging_key(key)] = (original, "image/png")
    image_store.before_put = lambda _: image_store.objects.update({storage.staging_key(key): (b"bad", "text/plain")})
    assert storage.finalize_upload(key).size == len(original)
    assert image_store.objects[key] == (original, "image/png")


def test_concurrent_finalizer_keeps_winner_and_returns_its_size(storage, image_store):
    key = "event-series/1/race.png"
    winner = png("blue")
    image_store.objects[storage.staging_key(key)] = (png() + b"other length", "image/png")
    image_store.before_put = lambda final: image_store.objects.update({final: (winner, "image/png")})
    result = storage.finalize_upload(key)
    assert result.status == "ok" and result.size == len(winner)
    assert image_store.objects[key] == (winner, "image/png")
    assert not image_store.writes


def test_storage_failure_is_retryable_and_keeps_staging(storage, image_store, monkeypatch):
    key = "event/1/retry.png"
    image_store.objects[storage.staging_key(key)] = (png(), "image/png")
    def fail(**kwargs):
        raise ClientError({"Error": {"Code": "AccessDenied"}}, "PutObject")
    monkeypatch.setattr(image_store, "put_object", fail)
    with pytest.raises(StorageUnavailable):
        storage.finalize_upload(key)
    assert storage.staging_key(key) in image_store.objects and key not in image_store.objects

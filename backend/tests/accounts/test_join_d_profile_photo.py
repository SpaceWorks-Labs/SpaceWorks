"""JOIN-D: the account-level profile photo -- staging-only presign, consent, EXIF strip, replace, erasure, export."""
from io import BytesIO

import pytest
from django.urls import reverse
from PIL import Image
from rest_framework.exceptions import ErrorDetail, ValidationError

from apps.accounts import profile_photo_storage as photos
from apps.accounts.models import AccountProfilePhoto, User
from apps.audit.models import AuditLog
from apps.evidence import storage
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)
# Decision 2099 (line-web-03-r2 F3): every finalise sends the consent text version and the locale it was shown in.
CONSENT = {"consent_version": photos.PROFILE_PHOTO_CONSENT_VERSION, "consent_locale": "en"}


def jpeg_with_exif(size=(1600, 1000)):
    image = Image.new("RGB", size, (30, 120, 200))
    exif = Image.Exif()
    exif[0x0112] = 6
    exif[0x8825] = {2: (51.0, 30.0, 0.0), 4: (0.0, 7.0, 0.0)}
    out = BytesIO()
    image.save(out, format="JPEG", exif=exif)
    return out.getvalue()


@pytest.fixture
def person():
    return User.objects.create_user(username="join-d-person", email="join-d-person@example.test", password="pw")


@pytest.fixture
def objects(monkeypatch):
    """Only storage I/O is faked; the views, service, rows and audits are real."""
    rows = {}
    monkeypatch.setattr(storage, "object_size", lambda key: len(rows[key]) if key in rows else None)
    monkeypatch.setattr(storage, "validate_evidence_object", lambda key: None)
    monkeypatch.setattr(storage, "delete_object", lambda key: rows.pop(key, None))
    monkeypatch.setattr(photos, "_read", lambda key: rows.get(key))
    monkeypatch.setattr(photos, "_write", lambda key, data: rows.update({key: data}))
    monkeypatch.setattr(photos, "photo_url", lambda photo: None if photo is None else f"https://signed.test/{photo.object_key}")
    return rows


def stage(person, objects, name="a", data=None):
    key = f"{photos.key_prefix(person)}{name}"
    objects[storage.staging_key(key)] = data or jpeg_with_exif()
    return key


def test_presign_only_hands_out_the_staging_key_in_the_account_namespace(person, monkeypatch):
    seen = {}

    def fake_presign(key, content_type, **kwargs):
        seen["key"], seen["kwargs"] = key, kwargs
        return {"url": "https://storage.test", "method": "PUT", "headers": {}}

    monkeypatch.setattr(storage, "presigned_upload", fake_presign)
    client = authenticated_client(person)
    url = reverse("member-profile-photo")
    refused = client.post(url, {"content_type": "application/pdf"}, format="json")
    assert (refused.status_code, refused.data["content_type"][0].code) == (400, "invalid")
    response = client.post(url, {"content_type": "image/jpeg", "size": 1000}, format="json")
    assert response.status_code == 201
    assert response.data["object_key"].startswith(f"account/{person.pk}/profile/")
    assert seen["kwargs"]["exact_bytes"] == 1000
    assert seen["kwargs"]["max_bytes"] == photos.max_bytes()


def test_finalize_needs_consent_strips_exif_and_stamps_the_row(person, objects):
    client = authenticated_client(person)
    key = stage(person, objects)
    url = reverse("member-profile-photo")
    refused = client.put(url, {"object_key": key, "consent": False, **CONSENT}, format="json")
    assert (refused.status_code, refused.data["consent"][0].code) == (400, "invalid")
    assert not AccountProfilePhoto.objects.exists() and storage.staging_key(key) in objects
    crop = {"x": 0.1, "y": 0.2, "width": 0.5, "height": 0.6}
    response = client.put(url, {"object_key": key, "consent": True, **CONSENT, "crop": crop}, format="json")
    assert response.status_code == 200
    photo = AccountProfilePhoto.objects.get(user=person)
    stored = objects[key]
    assert list(objects) == [key] and stored.startswith(b"\x89PNG")  # promoted once, staging gone
    with Image.open(BytesIO(stored)) as image:
        assert not image.getexif()  # GPS, make and orientation dropped by the re-encode
        assert image.size == (1000, 1600) or max(image.size) <= photos.MAX_EDGE
    assert (photo.content_type, photo.size_bytes, photo.consent_version) == ("image/png", len(stored), photos.PROFILE_PHOTO_CONSENT_VERSION)
    assert photo.consent_at and (photo.crop_x, photo.crop_width) == (0.1, 0.5)
    assert response.data["has_photo"] is True and response.data["crop"]["height"] == 0.6
    assert "object_key" not in response.data
    assert AuditLog.objects.filter(action="account.profile_photo_updated", actor=person).count() == 1
    # A retry of the same key returns the existing photo without changing consent or promoting again.
    retry = client.put(url, {"object_key": key, "consent": True, **CONSENT, "crop": crop}, format="json")
    assert (retry.status_code, retry.json()) == (200, response.json())
    photo.refresh_from_db()
    assert (photo.crop_x, photo.crop_width) == (0.1, 0.5)
    assert list(objects) == [key] and objects[key] == stored
    assert AuditLog.objects.filter(action="account.profile_photo_updated", actor=person).count() == 1
    missing = client.put(url, {"object_key": f"{photos.key_prefix(person)}missing", "consent": True, **CONSENT}, format="json")
    assert (missing.status_code, missing.data["object_key"][0].code) == (400, "invalid")


def test_finalize_returns_a_coded_field_error_for_another_accounts_upload(person, objects):
    other = User.objects.create_user(username="join-d-foreign", email="join-d-foreign@example.test", password="pw")
    key = stage(other, objects)
    response = authenticated_client(person).put(
        reverse("member-profile-photo"), {"object_key": key, "consent": True, **CONSENT}, format="json",
    )
    assert response.status_code == 400
    error, = response.data["object_key"]
    assert isinstance(error, ErrorDetail) and error.code == "invalid"
    assert response.json() == {"object_key": ["Unknown upload."]}
    assert set(objects) == {storage.staging_key(key)}
    assert not AccountProfilePhoto.objects.exists()


def test_replace_deletes_the_old_object_and_remove_deletes_the_row_and_bytes(person, objects, django_capture_on_commit_callbacks):
    client = authenticated_client(person)
    url = reverse("member-profile-photo")
    first = stage(person, objects, "first")
    with django_capture_on_commit_callbacks(execute=True):
        assert client.put(url, {"object_key": first, "consent": True, **CONSENT}, format="json").status_code == 200
    second = stage(person, objects, "second")
    with django_capture_on_commit_callbacks(execute=True):
        assert client.put(url, {"object_key": second, "consent": True, **CONSENT}, format="json").status_code == 200
    assert list(objects) == [second] and AccountProfilePhoto.objects.get(user=person).object_key == second
    with django_capture_on_commit_callbacks(execute=True):
        assert client.delete(url).status_code == 200
    assert not objects and not AccountProfilePhoto.objects.exists()
    assert client.get(url).data["has_photo"] is False
    assert AuditLog.objects.filter(action="account.profile_photo_removed", actor=person).count() == 1


def test_foreign_and_malformed_keys_and_crops_are_refused(person, objects):
    other = User.objects.create_user(username="join-d-other", email="join-d-other@example.test", password="pw")
    foreign = stage(other, objects)
    for key in (foreign, f"{photos.key_prefix(person)}nested/key", "member-cards/1/key"):
        with pytest.raises(ValidationError, match="Unknown upload"):
            photos.finalize(person, object_key=key, consent=True)
    mine = stage(person, objects, "ok")
    for crop in ({"x": 2, "y": 0, "width": 1, "height": 1}, {"x": 0, "y": 0, "width": 0, "height": 1}, {"x": "a"}):
        with pytest.raises(ValidationError):
            photos.finalize(person, object_key=mine, consent=True, crop=crop)
    assert not AccountProfilePhoto.objects.exists()


def test_the_content_route_is_owner_only_and_never_a_public_url(person, objects, monkeypatch):
    client = authenticated_client(person)
    assert client.get(reverse("member-profile-photo-content")).status_code == 404
    key = stage(person, objects)
    client.put(reverse("member-profile-photo"), {"object_key": key, "consent": True, **CONSENT}, format="json")
    monkeypatch.setattr(photos, "photo_bytes", lambda photo: objects[photo.object_key])
    response = client.get(reverse("member-profile-photo-content"))
    assert response.status_code == 200 and response["Cache-Control"] == "no-store"
    assert response.content.startswith(b"\x89PNG")
    from rest_framework.test import APIClient
    assert APIClient().get(reverse("member-profile-photo-content")).status_code in (401, 403)


def test_account_purge_erases_the_photo_and_the_export_names_it_without_the_key(person, objects, django_capture_on_commit_callbacks):
    client = authenticated_client(person)
    key = stage(person, objects)
    client.put(reverse("member-profile-photo"), {"object_key": key, "consent": True, **CONSENT}, format="json")
    from apps.data_export.subject_account_profile import account_profile_records
    exported = account_profile_records(person)["profile_photo"]
    assert len(exported) == 1 and exported[0]["consent_version"] == photos.PROFILE_PHOTO_CONSENT_VERSION
    assert exported[0]["consent_locale"] == CONSENT["consent_locale"]
    assert "object_key" not in exported[0] and key not in str(exported)
    with django_capture_on_commit_callbacks(execute=True):
        assert photos.remove(person, audit_removal=False) is True
    assert not objects and not AccountProfilePhoto.objects.filter(user=person).exists()
    assert account_profile_records(person)["profile_photo"] == []


def test_the_account_purge_pipeline_removes_the_photo_row_and_bytes(objects, django_capture_on_commit_callbacks, settings):
    from datetime import timedelta

    from cryptography.fernet import Fernet
    from django.utils import timezone

    from apps.accounts import account_purge
    from apps.makerspaces.secrets import encrypt_value
    from tests.accounts import deletion_factories as f

    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    user = f.identity()
    user.email = "join-d-erasure@example.test"
    user.save(update_fields=["email"])
    key = stage(user, objects)
    photos.finalize(user, object_key=key, consent=True)
    assert key in objects
    user.is_active = False
    user.deletion_requested_at = timezone.now() - timedelta(days=91)
    user.deletion_purge_after = timezone.now() - timedelta(days=1)
    user.deletion_email_ciphertext = encrypt_value(user.email)
    user.save()
    from apps.accounts.account_obligations import AccountDeletionPending
    with pytest.raises(AccountDeletionPending) as refused:
        photos.finalize(user, object_key=key, consent=True)
    assert (refused.value.status_code, str(refused.value.detail["code"])) == (409, "account_deletion_pending")
    with django_capture_on_commit_callbacks(execute=True):
        account_purge.purge_account(user.pk, {"purged": 0, "skipped": 0, "failed": 0})
    assert not AccountProfilePhoto.objects.filter(user_id=user.pk).exists()
    assert key not in objects

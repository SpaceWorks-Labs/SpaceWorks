"""line-web-03-r2 F3 (decision 2099): the profile photo finalise records the consent text version and locale.

Missing or unknown version (or an unsupported locale) is a 400 and stores nothing; an accepted one is stored on the
photo, returned by the API, and kept in the append-only audit trail for every acceptance."""
import pytest
from django.urls import reverse
from rest_framework.exceptions import ValidationError

from apps.accounts import profile_photo_storage as photos
from apps.accounts.models import AccountProfilePhoto
from apps.audit.models import AuditLog
from tests.accounts.test_join_d_profile_photo import objects, person, stage  # noqa: F401  (fixtures)
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("extra, field", [
    ({"consent_locale": "en"}, "consent_version"),
    ({"consent_version": "1999-01", "consent_locale": "en"}, "consent_version"),
    ({"consent_version": photos.PROFILE_PHOTO_CONSENT_VERSION}, "consent_locale"),
    ({"consent_version": photos.PROFILE_PHOTO_CONSENT_VERSION, "consent_locale": "xx"}, "consent_locale"),
])
def test_finalise_without_or_with_an_unknown_version_or_locale_is_400_and_stores_nothing(person, objects, extra, field):  # noqa: F811
    key = stage(person, objects)
    response = authenticated_client(person).put(
        reverse("member-profile-photo"), {"object_key": key, "consent": True, **extra}, format="json")
    assert response.status_code == 400 and field in response.json()
    assert not AccountProfilePhoto.objects.exists()
    assert not AuditLog.objects.filter(action="account.profile_photo_updated").exists()


def test_the_accepted_version_and_locale_are_stored_returned_and_audited(person, objects):  # noqa: F811
    client = authenticated_client(person)
    key = stage(person, objects)
    response = client.put(reverse("member-profile-photo"), {
        "object_key": key, "consent": True, "consent_version": photos.PROFILE_PHOTO_CONSENT_VERSION,
        "consent_locale": "de"}, format="json")
    assert response.status_code == 200
    assert (response.json()["consent_version"], response.json()["consent_locale"]) == (
        photos.PROFILE_PHOTO_CONSENT_VERSION, "de")
    photo = AccountProfilePhoto.objects.get(user=person)
    assert (photo.consent_version, photo.consent_locale) == (photos.PROFILE_PHOTO_CONSENT_VERSION, "de")
    meta = AuditLog.objects.get(action="account.profile_photo_updated", actor=person).meta
    assert (meta["consent_version"], meta["consent_locale"]) == (photos.PROFILE_PHOTO_CONSENT_VERSION, "de")
    assert client.get(reverse("member-profile-photo")).json()["consent_locale"] == "de"


def test_the_service_refuses_an_unknown_version_too(person, objects):  # noqa: F811
    key = stage(person, objects)
    with pytest.raises(ValidationError, match="out of date"):
        photos.finalize(person, object_key=key, consent=True, consent_version="old")
    assert not AccountProfilePhoto.objects.exists()

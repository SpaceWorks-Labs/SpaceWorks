"""line-web-03-r3 F1 (decision 2099): the member-card photo records the consent text version the member was
shown and its language; an unknown version is refused with nothing written."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.evidence import storage
from apps.makerspaces import member_card_storage
from tests.makerspaces.test_join_d_card_photo import give_profile_photo, png, world  # noqa: F401
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def put(holder, card, rows, **extra):
    key = f"member-cards/{card.makerspace_id}/consent-{len(rows)}"
    rows[storage.staging_key(key)] = png((200, 10, 10))
    return authenticated_client(holder).put(reverse("member-card-photo", args=[card.makerspace_id]), {
        "object_key": key, "content_type": "image/png", "consent": True, **extra}, format="json")


def last_meta(holder):
    return AuditLog.objects.filter(action="member_card.photo_updated", actor=holder).latest("pk").meta


def test_unknown_version_is_refused_and_nothing_is_stored(world):
    _, _, holder, card, rows = world
    response = put(holder, card, rows, consent_version="1999-01")
    assert response.status_code == 400 and "consent_version" in response.data
    card.refresh_from_db()
    assert card.photo_object_key == "" and card.photo_consent_at is None
    assert not AuditLog.objects.filter(action="member_card.photo_updated").exists()


def test_absent_version_records_the_current_one_and_no_language(world):
    _, _, holder, card, rows = world
    assert put(holder, card, rows).status_code == 200
    card.refresh_from_db()
    assert card.photo_consent_version == member_card_storage.PHOTO_CONSENT_VERSION == "2026-12"
    assert card.photo_consent_locale == ""


def test_sent_version_and_language_are_on_the_card_and_in_the_audit_row(world):
    _, _, holder, card, rows = world
    assert put(holder, card, rows, consent_version="2026-12", consent_locale="de").status_code == 200
    card.refresh_from_db()
    assert (card.photo_consent_version, card.photo_consent_locale) == ("2026-12", "de")
    meta = last_meta(holder)
    assert (meta["consent_version"], meta["consent_locale"]) == ("2026-12", "de")


def test_unknown_language_is_refused(world):
    _, _, holder, card, rows = world
    assert put(holder, card, rows, consent_version="2026-12", consent_locale="xx-nope").status_code == 400


def test_copy_from_profile_records_the_language(world):
    _, _, holder, card, rows = world
    give_profile_photo(holder, rows)
    response = authenticated_client(holder).post(
        reverse("member-card-photo-from-profile", args=[card.makerspace_id]),
        {"consent": True, "consent_version": "2026-12", "consent_locale": "de"}, format="json")
    assert response.status_code == 200
    card.refresh_from_db()
    assert (card.photo_consent_version, card.photo_consent_locale) == ("2026-12", "de")
    assert last_meta(holder)["consent_locale"] == "de"


def test_copy_from_profile_refuses_an_unknown_version_before_writing(world):
    _, _, holder, card, rows = world
    give_profile_photo(holder, rows)
    before = set(rows)
    response = authenticated_client(holder).post(
        reverse("member-card-photo-from-profile", args=[card.makerspace_id]),
        {"consent": True, "consent_version": "1999-01"}, format="json")
    assert response.status_code == 400
    assert set(rows) == before


def test_removing_the_photo_clears_the_language(world):
    _, _, holder, card, rows = world
    assert put(holder, card, rows, consent_version="2026-12", consent_locale="de").status_code == 200
    assert authenticated_client(holder).delete(reverse("member-card-photo", args=[card.makerspace_id])).status_code == 200
    card.refresh_from_db()
    assert (card.photo_object_key, card.photo_consent_version, card.photo_consent_locale) == ("", "", "")

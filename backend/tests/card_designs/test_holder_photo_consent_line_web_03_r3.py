"""line-web-03-r3 F3 (decision 2099): the wallet holder photo (event and programme cards) records the consent text
version on the card and the version and language in the append-only audit row; an unknown version is refused."""
import pytest
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.card_designs import photos
from apps.card_designs.views_holder_photo import PhotoFinalizeSerializer
from tests.card_designs.test_holder_photo_quotas_cx7_p4a import world


def test_serializer_refuses_an_unknown_version_with_the_reload_message():
    serializer = PhotoFinalizeSerializer(data={"object_key": "k", "consent": True, "consent_version": "1999-01"})
    assert not serializer.is_valid()
    assert str(serializer.errors["consent_version"][0]) == "This consent text is out of date. Reload and agree again."


def test_serializer_takes_a_known_version_and_language_and_leaves_both_optional():
    assert PhotoFinalizeSerializer(data={"object_key": "k", "consent": True, "consent_version": "2026-12",
                                         "consent_locale": "de"}).is_valid()
    assert PhotoFinalizeSerializer(data={"object_key": "k", "consent": True}).is_valid()
    assert not PhotoFinalizeSerializer(data={"object_key": "k", "consent": True, "consent_locale": "xx-nope"}).is_valid()


def test_service_refuses_an_unknown_version():
    with pytest.raises(ValidationError) as refusal:
        photos._check_consent_version("1999-01")
    assert "consent_version" in refusal.value.detail
    assert photos.CARD_PHOTO_CONSENT_VERSION == "2026-12"


@pytest.mark.django_db
def test_unknown_version_writes_nothing(settings, monkeypatch):
    space, actor, cards, put = world("event", "upload_bytes", settings, monkeypatch)
    with pytest.raises(ValidationError):
        photos.attach_bytes(actor, "event_card", cards[0], b"x" * 5, consent=True, consent_version="1999-01")
    cards[0].refresh_from_db()
    assert cards[0].photo_object_key == "" and not put.called
    assert not AuditLog.objects.filter(action="event_card.photo_updated").exists()


@pytest.mark.django_db
def test_version_on_the_card_and_version_and_language_in_the_audit_row(settings, monkeypatch):
    space, actor, cards, _ = world("event", "upload_bytes", settings, monkeypatch)
    photos.attach_bytes(actor, "event_card", cards[0], b"x" * 5, consent=True, consent_version="2026-12", consent_locale="de")
    cards[0].refresh_from_db()
    assert cards[0].photo_consent_version == "2026-12"
    meta = AuditLog.objects.get(action="event_card.photo_updated").meta
    assert (meta["consent_version"], meta["consent_locale"]) == ("2026-12", "de")

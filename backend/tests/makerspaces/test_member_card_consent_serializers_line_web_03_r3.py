"""line-web-03-r3 F1, database-free: both member-card photo routes take the consent record (decision 2099)."""
import pytest

from apps.makerspaces.member_card_photo_review_views import FromProfileSerializer
from apps.makerspaces.member_card_serializers import MemberCardPhotoFinalizeSerializer
from apps.makerspaces.member_card_storage import PHOTO_CONSENT_VERSION, PHOTO_CONSENT_VERSIONS

PUT = {"object_key": "member-cards/1/x", "content_type": "image/png", "consent": True}
COPY = {"consent": True}


def test_the_current_version_is_the_web_s():
    assert PHOTO_CONSENT_VERSION == "2026-12" and PHOTO_CONSENT_VERSIONS == {"2026-12"}


@pytest.mark.parametrize("serializer,base", [(MemberCardPhotoFinalizeSerializer, PUT), (FromProfileSerializer, COPY)])
def test_unknown_version_is_refused_with_the_reload_message(serializer, base):
    data = serializer(data={**base, "consent_version": "1999-01"})
    assert not data.is_valid()
    assert str(data.errors["consent_version"][0]) == "This consent text is out of date. Reload and agree again."


@pytest.mark.parametrize("serializer,base", [(MemberCardPhotoFinalizeSerializer, PUT), (FromProfileSerializer, COPY)])
def test_sent_record_is_passed_on_and_absent_record_is_the_current_version(serializer, base):
    sent = serializer(data={**base, "consent_version": "2026-12", "consent_locale": "de"})
    assert sent.is_valid() and sent.consent_record() == {"consent_version": "2026-12", "consent_locale": "de"}
    absent = serializer(data=base)
    assert absent.is_valid() and absent.consent_record() == {"consent_version": "2026-12", "consent_locale": ""}
    assert not serializer(data={**base, "consent_locale": "xx-nope"}).is_valid()

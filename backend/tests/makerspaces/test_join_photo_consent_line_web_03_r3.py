"""line-web-03-r3 F2 (decision 2099): the join and renewal photos carry the consent text version and language the
person was shown, refuse an unknown version, and hand both to the card photo when it is applied."""
import json
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from rest_framework.exceptions import ValidationError

from apps.evidence import storage
from apps.makerspaces import member_card_storage, membership_join_fields, membership_renewal_conditions
from apps.makerspaces.models import MembershipRequest
from tests.makerspaces.test_member_card_photo_lifecycle import photo_card  # noqa: F401

SPACE = SimpleNamespace(pk=1)
PHOTO = {"object_key": "member-cards/1/upload", "content_type": "image/jpeg", "consent": True}


@pytest.fixture
def staged(monkeypatch):
    monkeypatch.setattr(storage, "object_size", lambda _: 10)


def test_join_photo_refuses_an_unknown_version(staged):
    with pytest.raises(ValidationError) as refusal:
        membership_join_fields._photo(SPACE, {**PHOTO, "consent_version": "1999-01"}, 10)
    assert "consent_version" in refusal.value.detail


def test_join_photo_refuses_an_unknown_language(staged):
    with pytest.raises(ValidationError) as refusal:
        membership_join_fields._photo(SPACE, {**PHOTO, "consent_version": "2026-12", "consent_locale": "xx-nope"}, 10)
    assert "consent_locale" in refusal.value.detail


def test_join_photo_keeps_the_sent_version_and_language(staged):
    stored = membership_join_fields._photo(SPACE, {**PHOTO, "consent_version": "2026-12", "consent_locale": "de"}, 10)
    assert (stored["consent_version"], stored["consent_locale"]) == ("2026-12", "de")


def test_join_photo_without_a_record_stores_the_current_version_and_no_language(staged):
    stored = membership_join_fields._photo(SPACE, PHOTO, 10)
    assert (stored["consent_version"], stored["consent_locale"]) == (member_card_storage.PHOTO_CONSENT_VERSION, "")


def test_join_photo_still_refuses_unknown_keys(staged):
    with pytest.raises(ValidationError):
        membership_join_fields._photo(SPACE, {**PHOTO, "consent_text": "anything"}, 10)


@pytest.mark.parametrize("locale", [None, 5, ["de"]])
def test_join_photo_refuses_a_locale_that_is_not_a_string(staged, locale):
    # line-web-03-r4 F2: a stored null would fail the NOT NULL card column at activation.
    with pytest.raises(ValidationError) as refusal:
        membership_join_fields._photo(SPACE, {**PHOTO, "consent_locale": locale}, 10)
    assert "consent_locale" in refusal.value.detail


@pytest.mark.parametrize("version", [[], {}, None, 2026])
def test_join_photo_refuses_a_version_that_is_not_a_string(staged, version):
    # line-web-03-r4 F2: an unhashable version raised TypeError (a 500) in the known-set check.
    with pytest.raises(ValidationError) as refusal:
        membership_join_fields._photo(SPACE, {**PHOTO, "consent_version": version}, 10)
    assert "consent_version" in refusal.value.detail


def test_failed_join_photo_is_logged_with_its_cause(monkeypatch, caplog):
    from apps.makerspaces.models import MemberCard

    def fail(**_kwargs):
        raise RuntimeError("card save failed")
    monkeypatch.setattr(MemberCard, "objects", SimpleNamespace(filter=fail))
    with caplog.at_level("WARNING", logger=membership_join_fields.logger.name):
        assert membership_join_fields.apply_join_photo(SimpleNamespace(pk=3, makerspace_id=1)) is False
    record = next(r for r in caplog.records if r.getMessage() == "membership_join_photo_failed")
    assert record.exc_info and "card save failed" in str(record.exc_info[1])


def test_failed_renewal_photo_is_logged_with_its_cause(monkeypatch, caplog):
    from apps.makerspaces.models import MakerspaceMembership, MemberCard
    card = SimpleNamespace(pk=3)
    one = lambda value: SimpleNamespace(filter=lambda **kw: SimpleNamespace(  # noqa: E731
        first=lambda: value, select_related=lambda *a: SimpleNamespace(first=lambda: value)))
    monkeypatch.setattr(MakerspaceMembership, "objects", one(SimpleNamespace(pk=9, makerspace_id=1)))
    monkeypatch.setattr(MemberCard, "objects", one(card))
    monkeypatch.setattr(membership_renewal_conditions.transaction, "atomic", lambda: _Boom())
    with caplog.at_level("WARNING", logger=membership_renewal_conditions.__name__):
        assert membership_renewal_conditions.apply_renewal_photo(9, object()) is False
    record = next(r for r in caplog.records if r.getMessage() == "membership_renewal_photo_failed")
    assert record.exc_info and "card save failed" in str(record.exc_info[1])


class _Boom:
    def __enter__(self):
        raise RuntimeError("card save failed")

    def __exit__(self, *exc):
        return False


def _stored_photo(card, **record):
    key = f"member-cards/{card.makerspace_id}/join"
    return MembershipRequest.objects.create(
        makerspace=card.makerspace, user=card.membership.user, state="active", admission_managed=True,
        application_answers=json.dumps({"answers": [], "join_fields": {"photo": {
            "object_key": key, "content_type": "image/jpeg", **record}}}))


def _mock_storage(monkeypatch):
    # The storage work runs first, with no row lock; the locked part then takes what it prepared.
    monkeypatch.setattr(member_card_storage, "photo_upload", lambda card, **_: nullcontext(b"png"))
    finalise = Mock()
    monkeypatch.setattr(member_card_storage, "finalize_photo", finalise)
    return finalise


@pytest.mark.django_db
@pytest.mark.parametrize("record,expected", [({"consent_version": "2026-12", "consent_locale": "de"}, ("2026-12", "de")),
                                             ({}, (member_card_storage.PHOTO_CONSENT_VERSION, ""))])
def test_join_photo_applies_the_record_to_the_card(photo_card, monkeypatch, record, expected):
    _, card = photo_card
    _stored_photo(card, **record)
    finalise = _mock_storage(monkeypatch)
    assert membership_join_fields.apply_join_photo(card) is True
    kwargs = finalise.call_args.kwargs
    assert (kwargs["consent_version"], kwargs["consent_locale"], kwargs["prepared"]) == (*expected, b"png")


@pytest.mark.django_db
def test_renewal_photo_applies_the_record_to_the_card(photo_card, monkeypatch):
    _, card = photo_card
    _stored_photo(card, consent_version="2026-12", consent_locale="de")
    finalise = _mock_storage(monkeypatch)
    assert membership_renewal_conditions.apply_renewal_photo(card.membership_id, card.membership.user) is True
    kwargs = finalise.call_args.kwargs
    assert (kwargs["consent_version"], kwargs["consent_locale"]) == ("2026-12", "de")

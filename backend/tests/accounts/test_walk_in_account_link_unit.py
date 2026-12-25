"""persona-fx-borrowers F7 without a database: the real token, link and redeem checks with stubbed rows."""

from types import SimpleNamespace

import pytest
from django.core import signing
from rest_framework import serializers

from apps.accounts import walk_in_account_link as link
from apps.accounts.serializers_password_reset import ResetPasswordConfirmSerializer


def test_the_confirm_endpoint_reads_an_account_link_and_refuses_a_mixed_payload():
    alone = ResetPasswordConfirmSerializer(data={"account_link": "tok", "new_password": "x"})
    assert alone.is_valid(), alone.errors
    assert alone.validated_data["method"] == "account_link"
    mixed = ResetPasswordConfirmSerializer(data={"account_link": "tok", "uid": "1", "token": "t", "new_password": "x"})
    assert not mixed.is_valid()


def test_the_link_carries_the_token_in_the_fragment_on_the_space_own_address(settings):
    settings.PUBLIC_APP_BASE_URL = "https://app.example.test/"
    space = SimpleNamespace(frontend_domain="", frontend_domain_status="", DomainStatus=SimpleNamespace(VERIFIED="verified"))
    assert link.link_for(space, "abc") == "https://app.example.test/reset-password#account=abc"
    space.frontend_domain, space.frontend_domain_status = "lab.example.test", "verified"
    assert link.link_for(space, "abc") == "https://lab.example.test/reset-password#account=abc"


@pytest.fixture
def person(monkeypatch):
    user = SimpleNamespace(pk=7, email="walk@example.test", is_walk_in=True)
    monkeypatch.setattr(link, "_last_sending", lambda _user: 41)
    monkeypatch.setattr(link.User.objects, "get", lambda pk: user if pk == 7 else (_ for _ in ()).throw(link.User.DoesNotExist()))
    monkeypatch.setattr(link, "is_person", lambda _user: True)
    return user


def _refused(token):
    with pytest.raises(serializers.ValidationError) as caught:
        link.redeem(token, "Desk borrower account 2136!")
    return caught.value.detail["code"]


def test_a_token_ends_with_a_newer_sending_another_address_or_the_transition(person, monkeypatch):
    token = link.make_token(person)
    monkeypatch.setattr(link, "_last_sending", lambda _user: 42)
    assert _refused(token) == "account_link_invalid"
    monkeypatch.setattr(link, "_last_sending", lambda _user: 41)
    person.email = "other@example.test"
    assert _refused(token) == "account_link_invalid"
    person.email, person.is_walk_in = "walk@example.test", False
    assert _refused(token) == "account_link_invalid"


def test_a_forged_expired_or_unknown_token_is_refused_the_same_way(person, monkeypatch):
    assert _refused("not-a-token") == "account_link_invalid"
    assert _refused(signing.dumps({"u": 7, "s": link.state(person)}, salt="another")) == "account_link_invalid"
    assert _refused(signing.dumps({"u": 8, "s": []}, salt=link.SALT)) == "account_link_invalid"
    token = link.make_token(person)
    monkeypatch.setattr(link, "MAX_AGE", -1)
    assert _refused(token) == "account_link_invalid"

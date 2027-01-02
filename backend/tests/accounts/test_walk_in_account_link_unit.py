"""persona-fx-borrowers F7 without a database: the real token, link and redeem checks with stubbed rows."""

from unittest.mock import create_autospec
from contextlib import nullcontext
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
    user = SimpleNamespace(pk=7, email="walk@example.test", is_walk_in=True, is_active=True)
    monkeypatch.setattr(link, "password_login_enabled", lambda: True)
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


def test_password_sign_in_off_stops_the_sending_and_an_older_link(person, monkeypatch):
    token = link.make_token(person)
    monkeypatch.setattr(link, "password_login_enabled", lambda: False)
    monkeypatch.setattr(link, "transition_walk_in_to_account", lambda *a, **kw: pytest.fail("the step cannot be undone"))
    with pytest.raises(link.AccountLinkError) as caught:
        link.send(None, SimpleNamespace(pk=3), 7, "manage_members")
    assert caught.value.status_code == 409 and caught.value.detail["code"] == "account_link_password_off"
    assert _refused(token) == "account_link_password_off"


def test_a_switched_off_record_is_refused_before_a_mail(person, monkeypatch):
    monkeypatch.setattr(link.transaction, "atomic", nullcontext)
    monkeypatch.setattr(link, "lock_makerspace", create_autospec(link.lock_makerspace, return_value=None))
    monkeypatch.setattr(link, "_walk_in_of", lambda *_args: 7)
    monkeypatch.setattr(link.User.objects, "select_for_update", lambda: link.User.objects)
    monkeypatch.setattr(link, "_mail", lambda *_args: pytest.fail("a link that can never work"))
    person.is_active = False
    with pytest.raises(link.AccountLinkError) as caught:
        link.send(None, SimpleNamespace(pk=3), 7, "manage_members")
    assert caught.value.status_code == 409 and caught.value.detail["code"] == "account_link_not_possible"


def test_a_switched_off_record_gets_no_account(person):
    token = link.make_token(person)
    person.is_active = False
    assert _refused(token) == "account_link_invalid"


@pytest.fixture
def locked(person, monkeypatch):
    """The row as the transition reads it under the lock; a test changes it after the first checks passed."""
    row = SimpleNamespace(**vars(person), saved=False, set_password=lambda _password: None)
    row.save = lambda update_fields: setattr(row, "saved", True)

    def transition(_user, *, actor, credential_writer, address_proven):
        row.is_walk_in = False
        credential_writer(row)
        return row

    monkeypatch.setattr(link, "transition_walk_in_to_account", transition)
    monkeypatch.setattr(link, "_has_account", lambda _address, _besides: False)
    monkeypatch.setattr("apps.accounts.services_password_reset_confirmation.validate_recovery_password", lambda *_args: None)
    return row


def test_the_locked_row_is_checked_again(person, locked, monkeypatch):
    token = link.make_token(person)
    locked.email = "corrected@example.test"
    assert _refused(token) == "account_link_invalid" and not locked.saved
    locked.email, locked.is_active = person.email, False
    assert _refused(token) == "account_link_invalid" and not locked.saved
    locked.is_active, locked.email = True, ""  # the transition drops an address another account took
    answers = iter([False, True])
    monkeypatch.setattr(link, "_has_account", lambda _address, _besides: next(answers))
    assert _refused(token) == "account_link_address_taken" and not locked.saved
    monkeypatch.setattr(link, "_has_account", lambda _address, _besides: False)
    locked.email = person.email
    assert link.redeem(token, "Desk borrower account 2136!") is locked and locked.saved and locked.email_verified_at


def test_a_sign_up_saved_in_the_same_moment_reads_as_a_taken_address(person, locked, monkeypatch):
    def collide(*_args, **_kwargs):
        raise link.IntegrityError('duplicate key value violates unique constraint "uniq_person_email"')

    monkeypatch.setattr(link, "transition_walk_in_to_account", collide)
    assert _refused(link.make_token(person)) == "account_link_address_taken"


def test_the_refusals_name_only_steps_that_exist(person, locked, monkeypatch):
    monkeypatch.setattr(link, "_has_account", lambda _address, _besides: True)
    with pytest.raises(serializers.ValidationError) as caught:
        link.redeem(link.make_token(person), "Desk borrower account 2136!")
    assert str(caught.value.detail["detail"]) == (
        "This e-mail address already has an account. Sign in with it. Your desk loans stay on the space's record; "
        "ask the desk about them.")

"""persona-fx-borrowers F1 without a database: who is mailed, what the link carries, and what ends it."""
from unittest.mock import create_autospec
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from django.core import signing
from rest_framework import serializers

from apps.accounts import walk_in_contact as contact
from apps.hardware_requests import notifications_p2_email as policy


@pytest.fixture
def desk(monkeypatch, settings):
    settings.PUBLIC_APP_BASE_URL = "https://app.example.test/"
    entries, mails = [], []
    space = SimpleNamespace(pk=3, name="Lab", slug="lab", frontend_domain="", frontend_domain_status="",
                            DomainStatus=SimpleNamespace(VERIFIED="verified"))
    user = SimpleNamespace(pk=7, email="walk@example.test", is_walk_in=True, is_active=True,
                           _meta=SimpleNamespace(label_lower="accounts.user"))

    class Rows(list):
        def exists(self):
            return bool(self)

        def filter(self, **_):
            return self

    monkeypatch.setattr(contact, "_entries", lambda action, person: Rows(
        row for row in entries if row == (action, contact.address_digest(person.email))))
    monkeypatch.setattr(contact.audit, "record", lambda actor, action, **kw: entries.append((action, kw["meta"]["address_digest"])))
    monkeypatch.setattr(contact.transaction, "on_commit", lambda call: call())
    monkeypatch.setattr(contact.transaction, "atomic", nullcontext)
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.tenant_write", lambda _space_id: nullcontext())
    monkeypatch.setattr("apps.makerspaces.servability.is_servable", lambda _space, **_more: True)
    monkeypatch.setattr(contact, "lock_makerspace", create_autospec(contact.lock_makerspace, side_effect=lambda *_args, **_kwargs: space))
    monkeypatch.setattr(contact.User.objects, "select_for_update", lambda: SimpleNamespace(get=lambda pk: user))
    monkeypatch.setattr(contact, "is_person", lambda _user: True)
    monkeypatch.setattr("apps.makerspaces.platform.module_enabled", lambda _space, _key: True)
    monkeypatch.setattr("config.locale_resolution.override_for", lambda *_, **_more: nullcontext())
    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", lambda **kw: mails.append(kw))
    return SimpleNamespace(space=space, user=user, mails=mails)


def _token(mail):
    return mail["text_body"].split("#token=", 1)[1].split()[0]


def _refused(token):
    with pytest.raises(serializers.ValidationError) as caught:
        contact.confirm(token)
    return caught.value.detail["code"]


def test_an_address_gets_one_mail_with_the_confirm_link_and_the_privacy_notice(desk):
    assert contact.offer(None, desk.space, desk.user) is True
    assert contact.offer(None, desk.space, desk.user) is False
    [mail] = desk.mails
    assert mail["to_email"] == "walk@example.test"
    assert "https://app.example.test/confirm-contact#token=" in mail["text_body"]
    assert "https://app.example.test/m/lab/privacy" in mail["text_body"]


@pytest.mark.parametrize("change", [{"is_walk_in": False}, {"email": ""}])
def test_an_account_or_a_walk_in_without_an_address_gets_none(desk, change):
    vars(desk.user).update(change)
    assert contact.offer(None, desk.space, desk.user) is False and desk.mails == []


def test_the_link_works_once(desk):
    contact.offer(None, desk.space, desk.user)
    token = _token(desk.mails[0])
    assert not contact.confirmed(desk.user)
    assert contact.confirm(token) == "Lab"
    assert contact.confirmed(desk.user)
    assert _refused(token) == "contact_link_invalid"


def test_a_changed_address_needs_its_own_confirmation(desk):
    contact.offer(None, desk.space, desk.user)
    old = _token(desk.mails[0])
    desk.user.email = "other@example.test"
    assert _refused(old) == "contact_link_invalid"
    assert not contact.confirmed(desk.user)
    assert contact.offer(None, desk.space, desk.user) is True


def test_an_expired_or_foreign_token_is_refused(desk, monkeypatch):
    contact.offer(None, desk.space, desk.user)
    assert _refused(signing.dumps({"u": 7, "s": 3, "a": "x"}, salt="another")) == "contact_link_invalid"
    monkeypatch.setattr(contact, "MAX_AGE", -1)
    assert _refused(_token(desk.mails[0])) == "contact_link_invalid"


def test_loan_mail_needs_the_confirmation_and_the_address_on_the_loan(monkeypatch):
    person = SimpleNamespace(is_walk_in=True, email="walk@example.test")
    row = SimpleNamespace(requester_contact_email="walk@example.test")
    monkeypatch.setattr(policy.walk_in_contact, "confirmed", lambda _user: False)
    assert not policy._confirmed_walk_in(row, person)
    monkeypatch.setattr(policy.walk_in_contact, "confirmed", lambda _user: True)
    assert policy._confirmed_walk_in(row, person)
    row.requester_contact_email = "old@example.test"
    assert not policy._confirmed_walk_in(row, person)
    row.requester_contact_email, person.is_walk_in = person.email, False
    assert not policy._confirmed_walk_in(row, person)

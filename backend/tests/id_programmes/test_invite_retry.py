"""A retried invite has no stored body: it is written again with a new secret (no database needed)."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from apps.id_programmes import invites
from apps.integrations.delivery_content import content


@pytest.fixture
def card(monkeypatch):
    space = SimpleNamespace(pk=1)
    programme = SimpleNamespace(pk=7, name="Alumni", makerspace=space,
                                organization=SimpleNamespace(name="College"))
    row = SimpleNamespace(pk=3, name="One", email="One@example.test", programme=programme,
                          invite_digest="old", save=MagicMock())
    cards = MagicMock()
    cards.select_related.return_value.filter.return_value.first.return_value = row
    monkeypatch.setattr(invites.IdProgrammeCard, "objects", cards)
    monkeypatch.setattr(invites, "lock_audited_rows", lambda rows, role: SimpleNamespace(first=lambda: row))
    monkeypatch.setattr(invites.transaction, "atomic", nullcontext)
    monkeypatch.setattr("apps.makerspaces.servability.is_servable", lambda space: True)
    monkeypatch.setattr("apps.card_designs.switches.programmes_on", lambda space: True)
    monkeypatch.setattr("config.locale_resolution.override_for", lambda **kwargs: nullcontext())
    return row


def _log(text_body="", to_email="one@example.test"):
    return SimpleNamespace(text_body=text_body, to_email=to_email, subject="", html_body="",
                           source_id=7, makerspace_id=1, source_metadata={"card_id": 3})


def test_a_retry_writes_the_invite_again_with_a_new_secret(card):
    log = _log()
    assert invites._may_send(log) is True
    link = content(log).text_body
    token = link.split("invite=")[1].split("&")[0]
    assert card.invite_digest == invites._digest(token)
    card.save.assert_called_once_with(update_fields=["invite_digest", "updated_at"])
    assert log.text_body == ""  # the stored row stays without the secret


def test_the_first_delivery_keeps_the_secret_it_already_has(card):
    assert invites._may_send(_log(text_body="the link")) is True
    assert card.invite_digest == "old"
    card.save.assert_not_called()


def test_a_retry_to_an_address_the_card_no_longer_has_is_refused(card):
    assert invites._may_send(_log(to_email="earlier@example.test")) is False
    card.save.assert_not_called()

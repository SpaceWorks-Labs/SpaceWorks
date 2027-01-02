from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.card_designs import font_fetch
from apps.card_designs.models import CardFont

pytestmark = pytest.mark.django_db


def test_private_redirect_is_never_followed_and_records_failed_fetch(monkeypatch):
    font = CardFont.objects.create(family="Outfit", weight=400, state=CardFont.State.PENDING)
    original = "https://fonts.example.test/face.ttf"
    target = object()
    monkeypatch.setattr(font_fetch, "downloads_enabled", lambda: True)
    monkeypatch.setattr(font_fetch, "_css", lambda *_: {400: original})
    resolve = Mock(return_value=target)
    monkeypatch.setattr("apps.card_designs.image_adapter.url_policy.target", resolve)
    send = Mock(return_value=SimpleNamespace(status=302, headers={"location": "https://127.0.0.1/private.ttf"}))
    put = Mock()
    monkeypatch.setattr("apps.outbound_http.send", send)
    monkeypatch.setattr("apps.card_designs.storage.put_bytes", put)

    assert font_fetch.fetch_family("Outfit") == 0
    font.refresh_from_db()
    assert (font.state, font.error) == (CardFont.State.FAILED, "download_failed")
    resolve.assert_called_once_with(original, scope="space")
    send.assert_called_once()
    assert send.call_args.args == (target, "GET")
    put.assert_not_called()

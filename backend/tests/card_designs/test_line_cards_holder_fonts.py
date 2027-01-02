from types import SimpleNamespace
from unittest.mock import Mock

from apps.card_designs import cards, font_store, views_holder_face


def test_holder_font_route_serves_a_font_used_only_by_a_rich_text_span(monkeypatch):
    monkeypatch.setattr(views_holder_face, "live_card", lambda *args: (None, object()))
    monkeypatch.setattr(cards, "document_for", lambda *args: {
        "front": {"layers": [{"font_family": "Outfit", "spans": [{"font_family": "Gilroy Light"}]}]},
    })
    font = Mock(return_value=b"font-file")
    monkeypatch.setattr(font_store, "font_bytes", font)
    response = views_holder_face.MyCardFontView().get(SimpleNamespace(user=object()), "member_card", 1, "gilroy-light", 300)
    assert (response.status_code, response.content) == (200, b"font-file")
    font.assert_called_once_with("Gilroy Light", 300)

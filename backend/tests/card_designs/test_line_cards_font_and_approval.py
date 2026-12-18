from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.card_designs import font_fetch, views_approval
from apps.card_designs.models import CardApprovalSetting, CardFont


def test_font_catalogue_rejects_an_oversized_body_before_parsing(monkeypatch):
    response = SimpleNamespace(content=b"12345", raise_for_status=lambda: None)
    monkeypatch.setattr(font_fetch, "MAX_CATALOGUE_BYTES", 4)
    monkeypatch.setattr("httpx.get", lambda *args, **kwargs: response)
    with pytest.raises(ValueError, match="^catalogue_too_large$"):
        font_fetch._css("Outfit", [400])


def test_approval_payload_uses_one_query_for_all_org_levels(monkeypatch):
    space = object()
    rows = Mock()
    rows.filter.return_value.values_list.return_value = [(None, "membership", False), (7, "event", True)]
    read = Mock(return_value=rows)
    monkeypatch.setattr(CardApprovalSetting.objects, "filter", read)
    monkeypatch.setattr(views_approval, "organisations_for", lambda space: [SimpleNamespace(pk=7, name="Org")])
    monkeypatch.setattr(views_approval, "_group_available", lambda *args: True)
    output = views_approval.payload(space)
    read.assert_called_once_with(makerspace=space, programme__isnull=True, event__isnull=True)
    assert output["groups"][0]["space"] is False
    assert output["organisations"] == [{"id": 7, "name": "Org", "membership": None, "event": True}]


def test_font_states_for_a_page_share_one_database_query(monkeypatch):
    rows = Mock()
    rows.values_list.return_value = [("Font A", CardFont.State.PENDING), ("Font B", CardFont.State.READY)]
    pending_rows = Mock(return_value=rows)
    monkeypatch.setattr(CardFont.objects, "filter", pending_rows)
    assert font_fetch.states_for(["Font A", "Font B", "Font C"]) == {
        "Font A": "preparing", "Font B": "ready", "Font C": "not_fetched",
    }
    pending_rows.assert_called_once_with(family__in=["Font A", "Font B", "Font C"])


@pytest.mark.django_db
def test_stale_font_fetch_cannot_overwrite_the_ready_result(monkeypatch):
    font = CardFont.objects.create(family="Outfit", weight=400, state=CardFont.State.PENDING)
    monkeypatch.setattr(font_fetch, "downloads_enabled", lambda: True)
    monkeypatch.setattr(font_fetch, "_css", lambda *args: {400: "https://fonts.example.test/face.ttf"})

    def completed_elsewhere(url):
        CardFont.objects.filter(pk=font.pk).update(state=CardFont.State.READY, sha256="a" * 64)
        return b"stale fetch"

    monkeypatch.setattr(font_fetch, "_download", completed_elsewhere)
    write = Mock()
    monkeypatch.setattr("apps.card_designs.storage.put_bytes", write)
    assert font_fetch.fetch_family("Outfit") == 0
    font.refresh_from_db()
    assert (font.state, font.sha256) == (CardFont.State.READY, "a" * 64)
    write.assert_not_called()

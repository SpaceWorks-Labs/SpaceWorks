"""Decision 960 item 7: the extra public-page sections (contract, projection, asset gate, live counts)."""
from copy import deepcopy
from uuid import uuid4
import pytest
from rest_framework.exceptions import ValidationError
from apps.makerspaces.public_page_contract import empty_document, normalize_document, reference_slots
from apps.makerspaces.public_page_sections_extra import embed_url
from apps.makerspaces.public_page_live_counts import MIN_PUBLIC_COUNT, live_counts, month_bounds


def section(kind, payload, enabled=True):
    return {"id": str(uuid4()), "type": kind, "enabled": enabled, "payload": payload}


def doc(*sections, kind="makerspace"):
    document = empty_document(kind)
    document["sections"] += list(sections)
    return document


def test_old_documents_validate_unchanged():
    document = empty_document("makerspace")
    assert normalize_document(deepcopy(document), kind="makerspace") == document


def test_hero_requires_label_and_link_together():
    ok = section("hero", {"title": "", "headline": "Hi", "subheadline": "", "cta_label": "Join", "cta_url": "https://a.test/join"})
    assert normalize_document(doc(ok), kind="makerspace")
    for bad in ({"cta_label": "Join", "cta_url": ""}, {"cta_label": "", "cta_url": "https://a.test"},
                {"cta_label": "Join", "cta_url": "javascript:alert(1)"}):
        payload = {"title": "", "headline": "", "subheadline": "", **bad}
        with pytest.raises(ValidationError):
            normalize_document(doc(section("hero", payload)), kind="makerspace")


@pytest.mark.parametrize("url,expected", [
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"),
    ("https://youtu.be/dQw4w9WgXcQ", "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"),
    ("https://vimeo.com/123456", "https://player.vimeo.com/video/123456?dnt=1"),
    ("https://player.vimeo.com/video/123456", "https://player.vimeo.com/video/123456?dnt=1"),
])
def test_video_embeds_are_privacy_hosts(url, expected):
    assert embed_url(url) == expected


@pytest.mark.parametrize("url", ["https://evil.test/watch?v=dQw4w9WgXcQ", "https://www.youtube.com.evil.test/watch?v=dQw4w9WgXcQ",
                                 "https://youtube.com/watch?v=short", "https://vimeo.com/abc", "http://youtu.be/dQw4w9WgXcQ"])
def test_video_rejects_other_hosts_and_ids(url):
    with pytest.raises(ValidationError):
        normalize_document(doc(section("video", {"title": "", "url": url})), kind="makerspace")


def test_only_makerspace_may_use_live_counts_and_showcase():
    payload = {"title": "", "show_members": True, "show_items_available": False, "show_events_this_month": False}
    assert normalize_document(doc(section("live_counts", payload)), kind="makerspace")
    with pytest.raises(ValidationError):
        normalize_document(doc(section("live_counts", payload), kind="organization"), kind="organization")


def test_download_entry_shapes_and_asset_slots():
    entry_id = str(uuid4())
    asset = {"id": entry_id, "label": "Poster", "kind": "asset", "asset_id": 7, "public": True}
    document = normalize_document(doc(section("downloads", {"title": "", "entries": [asset]})), kind="makerspace")
    assert 7 in reference_slots(document)[0].values()
    for bad in ({"kind": "asset", "url": "https://a.test/x.pdf"}, {"kind": "link"}, {"kind": "link", "url": "https://a.test", "asset_id": 3}):
        row = {"id": str(uuid4()), "label": "X", "public": True, **bad}
        with pytest.raises(ValidationError):
            normalize_document(doc(section("downloads", {"title": "", "entries": [row]})), kind="makerspace")


def test_image_text_and_showcase_reference_assets():
    document = normalize_document(doc(
        section("image_text", {"title": "", "asset_id": 4, "image_side": "left", "markdown": "Hello"}),
        section("card_showcase", {"title": "", "items": [{"asset_id": 5, "name": "Gold", "caption": ""}]})), kind="makerspace")
    assert sorted(reference_slots(document)[0].values()) == [4, 5]
    with pytest.raises(ValidationError):
        normalize_document(doc(section("image_text", {"title": "", "asset_id": None, "image_side": "left", "markdown": "<script>x</script>"})), kind="makerspace")


@pytest.mark.django_db
def test_live_counts_suppress_small_numbers_and_scope_to_space(page_owner):
    from django.core.cache import cache
    cache.clear()
    space, _ = page_owner
    payload = {"title": "Now", "show_members": False, "show_items_available": False, "show_events_this_month": True}
    from apps.makerspaces import public_page_live_counts as mod
    mod._COUNTERS["events_this_month"] = lambda s: 4
    try:
        from unittest import mock
        with mock.patch.object(mod, "module_enabled", return_value=True):
            out = live_counts(space, payload)
            assert out["metrics"] == [{"key": "events_this_month", "value": None, "suppressed": True}]
            cache.clear()
            mod._COUNTERS["events_this_month"] = lambda s: MIN_PUBLIC_COUNT
            assert live_counts(space, payload)["metrics"][0]["value"] == MIN_PUBLIC_COUNT
    finally:
        mod._COUNTERS["events_this_month"] = mod._events_this_month
    assert not live_counts(space, {**payload, "show_events_this_month": False})


def test_month_bounds_wrap_the_year():
    from datetime import datetime, timezone
    start, end = month_bounds(datetime(2026, 12, 15, tzinfo=timezone.utc))
    assert end.year == start.year + 1 and end.month == 1


class _Assets:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class _Row:
    def __init__(self, pk, alt):
        self.pk, self.alt_text = pk, alt


class _Revision:
    def __init__(self, document):
        self.document = document
        self.page = type("P", (), {"assets": _Assets([_Row(4, "Poster"), _Row(5, "Card")])})()


def test_projection_only_exposes_public_downloads_and_page_images():
    from apps.makerspaces.public_page_projection import presentation_payload
    from apps.makerspaces.public_page_assets import public_asset_ids
    rows = [{"id": str(uuid4()), "label": "Public", "kind": "asset", "asset_id": 4, "public": True},
            {"id": str(uuid4()), "label": "Private", "kind": "asset", "asset_id": 5, "public": False},
            {"id": str(uuid4()), "label": "Link", "kind": "link", "url": "https://a.test/x.pdf", "public": True}]
    payload = {"title": "", "entries": rows}
    revision = _Revision({"cover_mode": "none", "cover_asset_id": None, "sections": [
        {"id": "s", "type": "downloads", "enabled": True, "payload": payload}]})
    out = presentation_payload("downloads", payload, revision, lambda pk: f"/a/{pk}/")
    assert [row["label"] for row in out["entries"]] == ["Public", "Link"]
    assert out["entries"][0]["url"] == "/a/4/"
    assert public_asset_ids(revision) == {4}
    assert presentation_payload("downloads", {"title": "", "entries": [rows[1]]}, revision, None) is None


def test_projection_video_and_showcase():
    from apps.makerspaces.public_page_projection import presentation_payload
    revision = _Revision({})
    video = presentation_payload("video", {"title": "T", "url": "https://youtu.be/dQw4w9WgXcQ"}, revision, None)
    assert video["embed_url"].startswith("https://www.youtube-nocookie.com/embed/")
    assert presentation_payload("video", {"title": "T", "url": ""}, revision, None) is None
    show = presentation_payload("card_showcase", {"title": "", "items": [
        {"asset_id": 5, "name": "Gold", "caption": ""}, {"asset_id": 99, "name": "Gone", "caption": ""}]}, revision, lambda pk: f"/a/{pk}/")
    assert [row["name"] for row in show["items"]] == ["Gold"]

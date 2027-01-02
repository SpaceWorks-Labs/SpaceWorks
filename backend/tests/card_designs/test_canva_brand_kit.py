"""Card Studio (lane L4): the editable space brand kit and the palette drawn from the logo.

GET/PUT scoping (404 outside the space, 403 without a card action), optimistic concurrency (409), the audit row with
changed keys only, font and colour validation, palette ranking/dedupe/AA hints, the fail-safe on hostile images
(decompression bomb, garbage, storage failure) and the OpenAPI entries.
"""
from io import BytesIO

import pytest
from django.core.cache import cache
from PIL import Image

from apps.audit.models import AuditLog
from apps.card_designs import brand_palette, resolution
from apps.card_designs.models import CardBrandKit
from tests.l3_local.helpers import card_space, client, custom_staff, manager, member

pytestmark = pytest.mark.django_db


def _url(space):
    return f"/api/v1/admin/makerspaces/{space.pk}/card-brand-kit"


def _png(draw):
    image = Image.new("RGBA", (200, 100), (0, 0, 0, 0))
    draw(image)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _paint(image, box, colour):
    image.paste(Image.new("RGBA", (box[2] - box[0], box[3] - box[1]), colour), box[:2])


@pytest.fixture(autouse=True)
def _fresh_cache():
    cache.clear()


# --- GET / PUT -------------------------------------------------------------------------------------------------------
def test_get_before_any_save_is_empty_with_revision_zero():
    space = card_space("bk-get")
    body = client(manager(space)).get(_url(space)).json()
    assert body == {"makerspace_id": space.pk, "makerspace_name": space.name, "logo_url": None, "heading_font": "", "body_font": "", "saved_colours": [], "revision": 0, "logo_colours": []}


def test_put_creates_then_updates_and_audits_only_the_changed_keys():
    space = card_space("bk-put")
    api = client(manager(space))
    first = api.put(_url(space), {"expected_revision": 0, "heading_font": "Bebas Neue", "body_font": "Outfit",
                                  "saved_colours": ["#1a2b3c", "#1A2B3C", "#ff0000"]}, format="json")
    assert first.status_code == 200
    assert first.json()["revision"] == 1 and first.json()["saved_colours"] == ["#1A2B3C", "#FF0000"]
    assert first.json()["heading_font"] == "Bebas Neue"
    row = AuditLog.objects.get(action="card_brand_kit.updated", makerspace=space)
    assert row.meta["fields"] == ["body_font", "heading_font", "saved_colours"] and row.meta["revision"] == 1
    second = api.put(_url(space), {"expected_revision": 1, "heading_font": "Pacifico", "body_font": "Outfit"},
                     format="json")
    assert second.status_code == 200 and second.json()["revision"] == 2
    last = AuditLog.objects.filter(action="card_brand_kit.updated", makerspace=space).order_by("-pk").first()
    assert last.meta["fields"] == ["heading_font"]  # body_font was sent but did not change


def test_a_put_that_changes_nothing_keeps_the_revision_and_writes_no_audit():
    space = card_space("bk-noop")
    api = client(manager(space))
    api.put(_url(space), {"expected_revision": 0, "heading_font": "Outfit"}, format="json")
    before = AuditLog.objects.filter(action="card_brand_kit.updated").count()
    again = api.put(_url(space), {"expected_revision": 1, "heading_font": "Outfit"}, format="json")
    assert again.status_code == 200 and again.json()["revision"] == 1
    assert AuditLog.objects.filter(action="card_brand_kit.updated").count() == before


def test_a_stale_revision_is_409_for_both_the_first_save_and_later_ones():
    space = card_space("bk-cas")
    api = client(manager(space))
    assert api.put(_url(space), {"expected_revision": 0, "heading_font": "Outfit"}, format="json").status_code == 200
    stale_first = api.put(_url(space), {"expected_revision": 0, "heading_font": "Pacifico"}, format="json")
    assert stale_first.status_code == 409
    api.put(_url(space), {"expected_revision": 1, "body_font": "Pacifico"}, format="json")
    assert api.put(_url(space), {"expected_revision": 1, "body_font": "Outfit"}, format="json").status_code == 409
    assert CardBrandKit.objects.get(makerspace=space).body_font == "Pacifico"


def test_a_blank_font_clears_it_and_legacy_gilroy_is_stored_as_outfit():
    space = card_space("bk-clear")
    api = client(manager(space))
    api.put(_url(space), {"expected_revision": 0, "heading_font": "Gilroy", "body_font": "Outfit"}, format="json")
    assert CardBrandKit.objects.get(makerspace=space).heading_font == "Outfit"
    cleared = api.put(_url(space), {"expected_revision": 1, "heading_font": ""}, format="json")
    assert cleared.json()["heading_font"] == ""


@pytest.mark.parametrize("payload,field", [
    ({"heading_font": "Not A Real Font 9000"}, "heading_font"),
    ({"body_font": "x" * 70}, "body_font"),
    ({"saved_colours": ["red"]}, "saved_colours"),
    ({"saved_colours": ["#12345"]}, "saved_colours"),
    ({"saved_colours": [f"#00000{i:X}" for i in range(13)]}, "saved_colours"),
    ({"saved_colours": "#000000"}, "saved_colours"),
])
def test_invalid_input_is_a_400_naming_the_field_and_nothing_is_saved(payload, field):
    space = card_space("bk-bad")
    response = client(manager(space)).put(_url(space), {"expected_revision": 0, **payload}, format="json")
    assert response.status_code == 400 and field in response.json()
    assert not CardBrandKit.objects.filter(makerspace=space).exists()


def test_expected_revision_is_required():
    space = card_space("bk-req")
    assert client(manager(space)).put(_url(space), {"heading_font": "Outfit"}, format="json").status_code == 400


def test_local_staff_without_a_card_action_get_403_and_plain_members_are_refused():
    space = card_space("bk-403")
    api = client(custom_staff(space, ["inventory_manager"]))
    assert api.get(_url(space)).status_code == 403
    assert api.put(_url(space), {"expected_revision": 0, "heading_font": "Outfit"}, format="json").status_code == 403
    assert client(member(space, "plain")[0]).get(_url(space)).status_code in (403, 404)
    assert not CardBrandKit.objects.filter(makerspace=space).exists()


def test_another_spaces_manager_gets_404_and_cannot_write():
    space = card_space("bk-x-a")
    api = client(manager(card_space("bk-x-b"), "intruder"))
    assert api.get(_url(space)).status_code == 404
    assert api.put(_url(space), {"expected_revision": 0, "heading_font": "Outfit"}, format="json").status_code == 404
    assert api.get("/api/v1/admin/makerspaces/999999/card-brand-kit").status_code == 404
    assert not CardBrandKit.objects.exists()


def test_each_space_keeps_its_own_kit():
    first, second = card_space("bk-iso-a"), card_space("bk-iso-b")
    client(manager(first)).put(_url(first), {"expected_revision": 0, "heading_font": "Pacifico"}, format="json")
    assert client(manager(second, "other")).get(_url(second)).json()["heading_font"] == ""


def test_the_anonymous_caller_is_refused():
    from rest_framework.test import APIClient
    space = card_space("bk-anon")
    assert APIClient().get(_url(space)).status_code in (401, 403)


# --- the design's brand-kit route carries the new keys -------------------------------------------------------------
def test_the_design_brand_kit_route_returns_fonts_colours_and_logo_colours(monkeypatch):
    space = card_space("bk-design")
    sm = manager(space)
    client(sm).put(_url(space), {"expected_revision": 0, "heading_font": "Bebas Neue", "saved_colours": ["#123456"]},
                   format="json")
    space.logo_key = "makerspace/1/design-logo.png"
    space.save(update_fields=["logo_key"])
    logo = _png(lambda image: _paint(image, (0, 0, 200, 100), (200, 30, 40, 255)))
    monkeypatch.setattr("apps.card_designs.images.read_public_image", lambda key: logo)
    design, _ = resolution.get_or_create(space, "member_cards", actor=sm)
    body = client(sm).get(f"/api/v1/admin/card-designs/{design.pk}/brand-kit").json()
    assert body["heading_font"] == "Bebas Neue" and body["saved_colours"] == ["#123456"] and body["revision"] == 1
    assert body["logo_colours"] and body["logo_colours"][0]["hex"] == "#C81E28"
    assert {"colours", "logos", "fonts"} <= set(body)


# --- palette ----------------------------------------------------------------------------------------------------------
def test_palette_ranks_by_coverage_drops_transparent_and_white_and_merges_near_duplicates():
    def draw(image):
        _paint(image, (0, 0, 120, 100), (200, 30, 40, 255))      # big red
        _paint(image, (120, 0, 150, 100), (205, 35, 45, 255))    # a near-duplicate red (merged)
        _paint(image, (150, 0, 180, 100), (20, 60, 200, 255))    # smaller blue
        _paint(image, (180, 0, 200, 100), (255, 255, 255, 255))  # white (dropped)
    colours = brand_palette.palette_from_png(_png(draw))
    assert colours[0] == "#C81E28"
    assert any(c.startswith("#14") for c in colours)
    assert "#FFFFFF" not in colours and len(colours) == 2


def test_palette_is_capped_at_six():
    def draw(image):
        for index, red in enumerate((0, 50, 100, 150, 200, 250)):
            for step, green in enumerate((0, 120, 240)):
                _paint(image, (index * 33, step * 33, index * 33 + 33, step * 33 + 33), (red, green, 255 - red, 255))
    assert len(brand_palette.palette_from_png(_png(draw))) <= 6


def test_an_all_transparent_or_all_white_logo_has_no_palette():
    assert brand_palette.palette_from_png(_png(lambda image: None)) == []
    assert brand_palette.palette_from_png(_png(lambda image: _paint(image, (0, 0, 200, 100), (255, 255, 255, 255)))) == []


def test_hints_follow_wcag_aa_on_white_and_on_the_dark_ink():
    rows = {row["hex"]: row for row in brand_palette.with_hints(["#0B1F66", "#FFE600"])}
    assert rows["#0B1F66"]["aa_text_on_white"] is True and rows["#0B1F66"]["aa_text_on_dark"] is False
    assert rows["#FFE600"]["aa_text_on_white"] is False and rows["#FFE600"]["aa_text_on_dark"] is True
    assert rows["#0B1F66"]["ratio_on_white"] > 4.5 and isinstance(rows["#FFE600"]["ratio_on_dark"], float)


@pytest.mark.parametrize("data", [b"", b"not an image", b"\x89PNG\r\n\x1a\n" + b"\x00" * 40, b"GIF89a" + b"\x00" * 30])
def test_garbage_bytes_yield_an_empty_palette_not_an_error(data):
    assert brand_palette.palette_from_png(data) == []


def test_a_decompression_bomb_is_refused_before_it_is_decoded():
    bomb = Image.new("1", (20000, 20000))  # 400 million pixels, a few hundred KB as a PNG
    buffer = BytesIO()
    bomb.save(buffer, format="PNG")
    assert len(buffer.getvalue()) < 8 * 1024 * 1024
    assert brand_palette.palette_from_png(buffer.getvalue()) == []


def test_storage_failure_or_a_missing_logo_returns_empty_and_is_not_cached(monkeypatch):
    space = card_space("bk-fail")
    assert brand_palette.logo_colours(space) == []
    space.logo_key = "makerspace/1/gone.png"
    monkeypatch.setattr("apps.card_designs.images.read_public_image", lambda key: None)
    assert brand_palette.logo_colours(space) == []
    logo = _png(lambda image: _paint(image, (0, 0, 200, 100), (10, 120, 60, 255)))
    monkeypatch.setattr("apps.card_designs.images.read_public_image", lambda key: logo)
    assert brand_palette.logo_colours(space)[0]["hex"] == "#0A783C"  # the earlier failure did not stick


def test_a_decoder_surprise_is_swallowed(monkeypatch):
    monkeypatch.setattr(brand_palette, "_ranked", lambda image: 1 / 0)
    logo = _png(lambda image: _paint(image, (0, 0, 200, 100), (10, 120, 60, 255)))
    assert brand_palette.palette_from_png(logo) == []


def test_the_palette_is_cached_per_logo_key(monkeypatch):
    space = card_space("bk-cache")
    space.logo_key = "makerspace/1/cached.png"
    calls = []
    logo = _png(lambda image: _paint(image, (0, 0, 200, 100), (10, 120, 60, 255)))

    def read(key):
        calls.append(key)
        return logo
    monkeypatch.setattr("apps.card_designs.images.read_public_image", read)
    brand_palette.logo_colours(space)
    brand_palette.logo_colours(space)
    assert calls == ["makerspace/1/cached.png"]


# --- OpenAPI ----------------------------------------------------------------------------------------------------------
def test_the_route_is_in_the_openapi_schema_with_its_error_responses():
    from drf_spectacular.generators import SchemaGenerator
    paths = SchemaGenerator().get_schema(request=None, public=True)["paths"]
    entry = next(value for path, value in paths.items() if path.endswith("/card-brand-kit"))
    assert {"get", "put"} <= set(entry)
    assert {"400", "403", "404", "409"} <= set(entry["put"]["responses"])

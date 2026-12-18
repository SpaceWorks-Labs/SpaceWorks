"""Card Studio built-in looks (lane L2, plan decision 9, ledger 961): no non-legacy built-in look, front or back, light or dark,
for any card domain (and no certificate look), carries a full-width decorative band across a card edge; every look still
validates; the resolver fallback for a never-published space stays the frozen legacy document."""
import json
from copy import deepcopy
from pathlib import Path

import pytest

from apps.card_designs import resolution
from apps.card_designs.default_templates import (CERTIFICATE_LOOKS, DEFAULT_FOR_DOMAIN, LABELS, THEMES, build, build_certificate,
                                                 default_document, new_default_document)
from apps.card_designs.default_templates.legacy import legacy_document
from apps.card_designs.layout import normalize_document
from apps.card_designs.rendering import RenderContext, render_pdf
from tests.l3_local.helpers import card_space, manager

FIXTURES = Path(__file__).resolve().parents[4] / "backend" / "apps" / "card_designs" / "fixtures"
DOMAINS = ("member_cards", "id_programme", "event_card", "event_ticket", "staff_cards")
FACES = ("front", "back")
TOUCH = 0.5  # mm: a layer this close to the trim counts as touching it
SPAN = 0.9  # a band or shape this share of the width or height is "full width"
DECORATIVE = ("band", "shape")  # a perforation is a tear line, not decoration


def edge_bands(side):
    """Names of the decorative layers that span >= 90 % of a side's width or height AND touch its trim."""
    width, height = side["page_width_mm"], side["page_height_mm"]
    found = []
    for item in side["layers"]:
        if item["kind"] not in DECORATIVE or item.get("hidden") or item.get("shape") == "line":
            continue
        spans = item["w_mm"] >= SPAN * width or item["h_mm"] >= SPAN * height
        touches = (item["x_mm"] <= TOUCH or item["y_mm"] <= TOUCH or item["x_mm"] + item["w_mm"] >= width - TOUCH
                   or item["y_mm"] + item["h_mm"] >= height - TOUCH)
        if spans and touches:
            found.append(item["name"] or item["id"])
    return found


def _band(x, y, w, h):
    return {"kind": "band", "name": "b", "id": "i", "x_mm": x, "y_mm": y, "w_mm": w, "h_mm": h}


def test_the_lint_predicate_flags_an_edge_band_and_spares_an_inset_panel():
    side = {"page_width_mm": 85.6, "page_height_mm": 53.98}
    assert edge_bands({**side, "layers": [_band(0, 0, 85.6, 14)]}) == ["b"]  # the old header band
    assert edge_bands({**side, "layers": [_band(0, 0, 6, 53.98)]}) == ["b"]  # the old accent strip
    assert edge_bands({**side, "layers": [_band(0, 40, 85.6, 14)]}) == ["b"]
    assert edge_bands({**side, "layers": [_band(3, 3, 79.6, 11.5)]}) == []  # inset 3 mm: a panel, not a band
    assert edge_bands({**side, "layers": [_band(0, 0, 20, 8)]}) == []  # touches the corner but is small


@pytest.mark.parametrize("domain", DOMAINS)
@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("key", sorted(LABELS))
def test_no_builtin_look_has_a_full_width_edge_band_on_either_face(key, theme, domain):
    document = build(key, domain, theme)
    for face in FACES:
        assert edge_bands(document[face]) == [], (key, theme, domain, face)


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("key", sorted(CERTIFICATE_LOOKS))
def test_no_certificate_look_has_a_full_width_edge_band(key, theme):
    document = build_certificate(key, theme)
    for face in FACES:
        assert edge_bands(document[face]) == [], (key, theme, face)


@pytest.mark.parametrize("domain", DOMAINS)
@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("key", sorted(LABELS))
def test_every_look_still_validates_with_contrast_and_renders_both_faces(key, theme, domain):
    document = normalize_document(build(key, domain, theme), check_contrast=True)
    assert document["back_enabled"] and document["back"]["layers"]
    assert render_pdf(document, RenderContext(values={"name": "Fathima Shenza", "space": "Tinkerspace"})).startswith(b"%PDF")


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("key", sorted(CERTIFICATE_LOOKS))
def test_every_certificate_look_still_validates_with_contrast(key, theme):
    assert normalize_document(build_certificate(key, theme), check_contrast=True)["kind"] == "certificate"


@pytest.mark.parametrize("domain", ("member_cards", "id_programme", "event_card"))
def test_a_look_keeps_everything_inside_the_trim(domain):
    for key in LABELS:
        for face in FACES:
            side = build(key, domain)[face]
            for item in side["layers"]:
                assert -0.01 <= item["x_mm"] and item["x_mm"] + item["w_mm"] <= side["page_width_mm"] + 0.01, (key, face, item["name"])
                assert -0.01 <= item["y_mm"] and item["y_mm"] + item["h_mm"] <= side["page_height_mm"] + 0.01, (key, face, item["name"])


def test_the_staff_pill_sits_clear_of_the_content_on_every_look():
    for key in LABELS:
        for theme in THEMES:
            side = build(key, "staff_cards", theme)["front"]
            pill = next(item for item in side["layers"] if item["name"] == "Staff pill")
            for other in side["layers"]:
                if other["kind"] in ("band", "shape", "perforation") or other["name"] == "Staff pill text":
                    continue
                apart = (pill["x_mm"] >= other["x_mm"] + other["w_mm"] or other["x_mm"] >= pill["x_mm"] + pill["w_mm"]
                         or pill["y_mm"] >= other["y_mm"] + other["h_mm"] or other["y_mm"] >= pill["y_mm"] + pill["h_mm"])
                assert apart, (key, theme, other["name"])


def test_the_back_looks_carry_the_matching_accent_pill():
    for key in LABELS:
        assert any(item["name"] == "Accent pill" for item in build(key, "member_cards")["back"]["layers"]), key


# --- the frozen fallback ----------------------------------------------------------------------------------------

def test_the_frozen_fallback_is_the_pre_canva_document_and_still_has_its_edge_bands():
    frozen = json.loads((FIXTURES / "legacy_defaults.json").read_text(encoding="utf-8"))["documents"]
    assert sorted(frozen) == sorted(DEFAULT_FOR_DOMAIN)
    for domain in DEFAULT_FOR_DOMAIN:
        assert default_document(domain) == frozen[domain] == legacy_document(domain)
        assert edge_bands(frozen[domain]["front"]), domain  # the legacy look is exactly what the lint forbids elsewhere
        assert edge_bands(new_default_document(domain)["front"]) == [], domain
        assert new_default_document(domain) != frozen[domain]


def test_the_fallback_hands_out_a_fresh_copy_each_time():
    first = default_document("member_cards")
    first["front"]["layers"].clear()
    assert default_document("member_cards")["front"]["layers"]


@pytest.mark.django_db
def test_a_space_that_never_published_resolves_to_the_frozen_document():
    document, owner = resolution.resolve(0, "member_cards")
    assert owner is None and document == legacy_document("member_cards")


@pytest.mark.django_db
def test_a_new_design_is_seeded_from_the_new_look_not_the_frozen_one():
    space = card_space("canva-looks-seed")
    design, created = resolution.get_or_create(space, "member_cards", actor=manager(space))
    assert created and edge_bands(design.document["front"]) == []
    assert design.document == normalize_document(deepcopy(new_default_document("member_cards")), check_contrast=False) \
        or design.document["front"]["layers"][0]["name"] == "Header panel"

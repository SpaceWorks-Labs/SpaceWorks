"""REVIEW-CARD-STUDIO: independent checks of the built-in looks (decision 961/962), the frozen fallback and the duplex print PDF.

These are confirmation guards written independently of lane L2's lint: rotation-aware boxes, a wider touch distance, every
look x domain x theme x face, plus the certificate looks and the seeded default.
"""
import math
import re

import pytest

from apps.card_designs import resolution
from apps.card_designs.default_templates import (CERTIFICATE_LOOKS, DEFAULT_FOR_DOMAIN, LABELS, THEMES, build, build_certificate,
                                                 new_default_document)
from apps.card_designs.default_templates.legacy import legacy_document
from apps.card_designs.layout import normalize_document
from apps.card_designs.models import CardDesign
from apps.card_designs.print_export import render_print_pdf
from apps.card_designs.rendering import RenderContext
from tests.l3_local.helpers import card_space, manager

DOMAINS = ("member_cards", "id_programme", "event_card", "event_ticket", "staff_cards")
TOUCH_MM = 2.0   # wider than lane L2's 0.5 mm: a band parked 1-2 mm off the trim is still an edge band
SPAN = 0.85


def _box(item):
    """Axis-aligned bounding box of a layer after its rotation (degrees about the centre)."""
    cx, cy = item["x_mm"] + item["w_mm"] / 2, item["y_mm"] + item["h_mm"] / 2
    turn = math.radians(item.get("rotation") or 0)
    w = abs(item["w_mm"] * math.cos(turn)) + abs(item["h_mm"] * math.sin(turn))
    h = abs(item["w_mm"] * math.sin(turn)) + abs(item["h_mm"] * math.cos(turn))
    return cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2


def edge_bands(side):
    width, height = side["page_width_mm"], side["page_height_mm"]
    found = []
    for item in side["layers"]:
        if item["kind"] not in ("band", "shape") or item.get("hidden") or item.get("shape") == "line":
            continue
        left, top, right, bottom = _box(item)
        spans = (right - left) >= SPAN * width or (bottom - top) >= SPAN * height
        touches = left <= TOUCH_MM or top <= TOUCH_MM or right >= width - TOUCH_MM or bottom >= height - TOUCH_MM
        if spans and touches:
            found.append(item.get("name") or item["id"])
    return found


@pytest.mark.parametrize("domain", DOMAINS)
@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("key", sorted(LABELS))
def test_no_builtin_look_has_an_edge_band_even_rotated_or_two_mm_off_the_trim(key, theme, domain):
    document = build(key, domain, theme)
    for face in ("front", "back"):
        assert edge_bands(document[face]) == [], (key, theme, domain, face)


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("key", sorted(CERTIFICATE_LOOKS))
def test_no_certificate_look_has_an_edge_band_even_rotated_or_two_mm_off_the_trim(key, theme):
    document = build_certificate(key, theme)
    for face in ("front", "back"):
        assert edge_bands(document[face]) == [], (key, theme, face)


@pytest.mark.parametrize("domain", DOMAINS)
def test_the_seeded_default_for_a_new_design_has_no_edge_band(domain):
    document = new_default_document(domain)
    for face in ("front", "back"):
        assert edge_bands(document[face]) == [], (domain, face)
    assert DEFAULT_FOR_DOMAIN[domain] in LABELS


def test_the_frozen_fallback_is_used_only_when_nothing_is_published():
    space = card_space("rc-fallback")
    sm = manager(space)
    assert resolution.resolve(space.pk, "member_cards")[1] is None
    assert resolution.resolve(space.pk, "member_cards")[0] == legacy_document("member_cards")
    design, _ = resolution.get_or_create(space, "member_cards", actor=sm)
    assert resolution.resolve(space.pk, "member_cards")[1] is None  # a draft alone never reaches holders
    published = new_default_document("member_cards")
    CardDesign.objects.filter(pk=design.pk).update(published_document=published, published_revision=design.revision)
    document, row = resolution.resolve(space.pk, "member_cards")
    assert row is not None and row.pk == design.pk and document == published and document != legacy_document("member_cards")


def test_a_two_sided_print_pdf_has_one_page_per_face_each_with_trim_bleed_and_crop_boxes():
    document = normalize_document(build("classic", "member_cards", "light"), check_contrast=False)
    pdf = render_print_pdf(document, RenderContext(values={"name": "Fathima Shenza"}), bleed_mm=3, crop_marks=True)
    assert len(re.findall(rb"/Type\s*/Page\b", pdf)) == 2
    assert len(re.findall(rb"/TrimBox", pdf)) == 2 and len(re.findall(rb"/BleedBox", pdf)) == 2
    one = render_print_pdf(document, RenderContext(values={"name": "Fathima Shenza"}), sides=("front",), bleed_mm=3)
    assert len(re.findall(rb"/Type\s*/Page\b", one)) == 1


pytestmark = pytest.mark.django_db

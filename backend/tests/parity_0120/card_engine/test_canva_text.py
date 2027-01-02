"""Lane L3 text engine on the server: text_case (after tag substitution and translation), curved text, hollow letters,
shrink-fit of curved text, the complex-script refusal, the certificate seal's ring text untouched, and every one of those
on the BACK face as on the front (decision 962)."""
import ast
import hashlib
import json
import math
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image
from rest_framework.exceptions import ValidationError

from apps.card_designs import layout_canva, rendering_curved, text_case
from apps.card_designs.layout import normalize_document
from apps.card_designs.rendering import RenderContext, render_png

from .conftest import document, layer

APP = Path(layout_canva.__file__).parent
FACES = ("front", "back")
MM = 300 / 25.4
HIGHLIGHT = {"colour": "#FFFF00", "pad_x_mm": 1, "pad_y_mm": 0.5, "radius_mm": 0.5}


def doc_of(layers, face, **top):
    base = document([] if face == "back" else layers, **top)
    if face == "back":
        base = {**base, "back_enabled": True, "back": {"layers": layers}}
    return normalize_document(base, check_contrast=False)


def render(layers, face="front", context=None, **top):
    return render_png(doc_of(layers, face, **top), context or RenderContext(values={"name": "fathima shenza"}), side=face)


def ink(data, box_mm):
    """Number of non-white pixels inside `box_mm` (x, y, w, h)."""
    image = Image.open(BytesIO(data)).convert("L")
    x, y, w, h = (round(value * MM) for value in box_mm)
    return sum(1 for value in image.crop((x, y, x + w, y + h)).getdata() if value < 200)


def bounds(data):
    image = Image.open(BytesIO(data)).convert("L").point(lambda v: 255 if v < 200 else 0)
    return image.getbbox()


def words(**extra):
    return layer("text", 3, 10, 48, 20, **{"text": "spacE woRKs", "font_family": "Outfit", "font_weight": 700,
                                           "font_size_pt": 18, "colour": "#000000", **extra})


def field(**extra):
    return layer("data_field", 3, 10, 48, 20, **{"field": "name", "text": "{{name}}", "font_family": "Outfit",
                                                 "font_weight": 700, "font_size_pt": 18, "colour": "#000000", **extra})


# --- the golden fixtures are what the real code writes (regenerate: python scripts/export_canva_fixtures l3) -------------

def _lane_script():
    import importlib.util
    path = Path(__file__).resolve().parents[4] / "scripts" / "export_canva_fixtures" / "l3_text.py"
    spec = importlib.util.spec_from_file_location("l3_text_fixtures", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("name", ["text_case.json", "curve_plan.json", "image_adjust.json"])
def test_the_l3_fixtures_are_what_the_code_writes(name):
    assert (APP / "fixtures" / name).read_text(encoding="utf-8") == _lane_script().render(name),         "run: python scripts/export_canva_fixtures l3"


# --- text_case: the pure function and the golden strings the TS twin shares -------------------------------------------

def test_the_golden_strings_match_the_checked_in_fixture():
    cases = json.loads((APP / "fixtures" / "text_case.json").read_text(encoding="utf-8"))["cases"]
    assert cases and all(text_case.apply_case(case["text"], case["mode"]) == case["expected"] for case in cases)


@pytest.mark.parametrize("source,expected", [
    ("o'brien", "O'Brien"), ("ANNE-MARIE SMITH", "Anne-Marie Smith"), ("don't STOP", "Don't Stop"),
    ("d’angelo", "D’Angelo"), ("émilie dupont", "Émilie Dupont"), ("3rd floor", "3rd Floor"),
    ("", ""), ("mary  jane", "Mary  Jane")])
def test_title_case_golden_strings(source, expected):
    assert text_case.apply_case(source, "title") == expected


def test_upper_lower_and_unknown_mode():
    assert text_case.apply_case("Straße", "upper") == "STRASSE"
    assert text_case.apply_case("ÉCOLE", "lower") == "école"
    assert text_case.apply_case("As Typed", None) == "As Typed"


def test_a_span_case_beats_the_layer_case_and_legacy_uppercase_maps_to_upper():
    assert text_case.span_case({"text_case": "lower"}, {"text_case": "upper"}) == "lower"
    assert text_case.span_case({}, {"text_case": "title", "uppercase": True}) == "title"  # text_case wins over uppercase
    assert text_case.span_case({}, {"uppercase": True}) == "upper"
    assert text_case.span_case({"uppercase": False}, {"uppercase": True}) is None
    assert text_case.span_case({"uppercase": True}, {}) == "upper"


# --- text_case on the page: a cased layer prints exactly as the already-cased text, front and back -----------------------

@pytest.mark.parametrize("face", FACES)
@pytest.mark.parametrize("mode,spelled", [("upper", "SPACE WORKS"), ("lower", "space works"), ("title", "Space Works")])
def test_text_case_prints_as_the_cased_text(face, mode, spelled):
    assert render([words(text_case=mode)], face) == render([words(text=spelled)], face)


@pytest.mark.parametrize("face", FACES)
def test_case_is_applied_after_tag_substitution(face):
    context = RenderContext(values={"name": "fathima SHENZA"})
    assert render([field(text_case="title")], face, context) == render([words(text="Fathima Shenza")], face, context)


@pytest.mark.parametrize("face", FACES)
def test_case_is_applied_after_translation(face):
    context = RenderContext(locale="ml")
    cased = words(text_case="upper", translations={"ml": "namaste lokam"})
    assert render([cased], face, context) == render([words(text="NAMASTE LOKAM")], face, context)


def test_text_case_wins_over_legacy_uppercase_on_the_page():
    assert render([words(text_case="lower", uppercase=True)]) == render([words(text="space works")])


@pytest.mark.parametrize("face", FACES)
def test_rich_text_cases_the_layer_and_each_span(face):
    rich = words(spans=[{"text": "spacE ", "text_case": "upper"}, {"text": "woRKs"}], text_case="title", highlight=HIGHLIGHT)
    typed = words(text="SPACE Works", spans=[{"text": "SPACE "}, {"text": "Works"}], highlight=HIGHLIGHT)
    assert render([rich], face) == render([typed], face)


# --- curved text -------------------------------------------------------------------------------------------------------

def plan(text="SPACE WORKS", sweep=120, **over):
    args = dict(sweep_deg=sweep, size=14, tracking=0, align="center", valign="top", box_w=200, box_h=120, shrink=True)
    return rendering_curved.curve_plan(list(text), [0.6] * len(text), **{**args, **over})


def test_a_rainbow_arches_up_and_a_smile_arches_down():
    up, down = plan(sweep=120), plan(sweep=-120)
    assert min(up["glyphs"], key=lambda glyph: abs(glyph["x"] - 100))["y"] < up["glyphs"][0]["y"]  # y is down
    assert min(down["glyphs"], key=lambda glyph: abs(glyph["x"] - 100))["y"] > down["glyphs"][0]["y"]
    assert up["glyphs"][0]["rot"] < 0 < up["glyphs"][-1]["rot"]
    assert down["glyphs"][0]["rot"] > 0 > down["glyphs"][-1]["rot"]


def test_the_arc_length_equals_the_text_width_and_spacing_is_even():
    result = plan(sweep=90, tracking=1)
    length = 11 * 0.6 * 14 + 10 * 1
    assert result["radius"] == pytest.approx(length / math.radians(90), abs=1e-3)
    centres = [glyph["x"] for glyph in result["glyphs"]]
    assert centres == sorted(centres) and centres[len(centres) // 2] == pytest.approx(100, abs=1)


def test_alignment_moves_the_arc_inside_the_box():
    left, centre, right = (plan(align=name, box_w=300) for name in ("left", "center", "right"))
    assert min(g["x"] for g in left["glyphs"]) < min(g["x"] for g in centre["glyphs"]) < min(g["x"] for g in right["glyphs"])


def test_shrink_to_fit_shrinks_a_curve_to_fit_the_box_and_stops_when_told_not_to():
    tight = plan("A VERY LONG CARD HEADING", sweep=100, size=20, box_w=110, box_h=70)
    assert tight["size"] < 20 and tight["width"] <= 110.01 and tight["height"] <= 70.01
    kept = plan("A VERY LONG CARD HEADING", sweep=100, size=20, box_w=110, box_h=70, shrink=False)
    assert kept["size"] == 20 and kept["width"] > 110
    assert plan("A VERY LONG CARD HEADING", sweep=100, size=20, box_w=20, box_h=10)["size"] == 6  # never below 6 pt


def test_a_zero_sweep_or_empty_text_has_no_glyphs():
    assert plan(sweep=0)["glyphs"] == []
    empty = rendering_curved.curve_plan([], [], sweep_deg=90, size=10, tracking=0, align="left", valign="top", box_w=9,
                                        box_h=9)
    assert empty["glyphs"] == []


def test_the_golden_curve_fixture_matches_the_plan():
    for case in json.loads((APP / "fixtures" / "curve_plan.json").read_text(encoding="utf-8"))["cases"]:
        assert rendering_curved.curve_plan(**case["input"]) == case["expected"], case["id"]


@pytest.mark.parametrize("face", FACES)
def test_curved_text_prints_on_an_arc_not_straight(face):
    straight, curved = render([words()], face), render([words(curve_deg=90)], face)
    assert straight != curved
    top, arc = bounds(straight), bounds(curved)
    assert (arc[3] - arc[1]) > (top[3] - top[1]) * 1.5   # the arc is taller than one straight line
    flipped = render([words(curve_deg=-90)], face)
    assert flipped != curved and ink(flipped, (0, 0, 54, 86)) > 0


@pytest.mark.parametrize("face", FACES)
def test_curved_text_cases_after_tags_like_straight_text(face):
    context = RenderContext(values={"name": "fathima shenza"})
    tagged = field(curve_deg=60, text_case="upper")
    typed = words(text="FATHIMA SHENZA", curve_deg=60)
    assert render([tagged], face, context) == render([typed], face, context)


def test_curved_text_is_refused_for_complex_scripts_on_save():
    with pytest.raises(ValidationError):
        doc_of([words(text="مرحبا", curve_deg=60)], "front")
    with pytest.raises(ValidationError):
        doc_of([words(text="നമസ്കാരം", curve_deg=60)], "back")


def test_a_merged_non_latin_value_draws_straight_instead_of_failing_the_print():
    context = RenderContext(values={"name": "مرحبا"})
    assert render([field(curve_deg=60)], "front", context) == render([field()], "front", context)


def test_latin_extended_text_is_curvable():
    assert rendering_curved.is_curvable("Émilie Østergaard Łódź")
    assert not rendering_curved.is_curvable("中")


# --- hollow letters ----------------------------------------------------------------------------------------------------

BIG = dict(font_size_pt=60, text="HM", w_mm=50, h_mm=30)


@pytest.mark.parametrize("face", FACES)
def test_hollow_letters_are_outlines_only(face):
    solid = ink(render([words(**BIG)], face), (3, 10, 48, 30))
    outline = ink(render([words(hollow=True, **BIG)], face), (3, 10, 48, 30))
    assert 0 < outline < solid * 0.6


@pytest.mark.parametrize("face", FACES)
def test_hollow_uses_the_stroke_colour_and_width_when_given(face):
    thin = render([words(hollow=True, stroke={"colour": "#FF0000", "width_pt": 0.5}, **BIG)], face)
    thick = render([words(hollow=True, stroke={"colour": "#FF0000", "width_pt": 3}, **BIG)], face)
    assert ink(thick, (3, 10, 48, 30)) > ink(thin, (3, 10, 48, 30)) * 2
    assert [p for p in Image.open(BytesIO(thick)).convert("RGB").getdata() if p[0] > 200 and p[1] < 80]


@pytest.mark.parametrize("face", FACES)
def test_hollow_curved_text_is_outlined(face):
    base = dict(font_size_pt=40, text="HM", curve_deg=60)
    filled = ink(render([words(**base)], face), (0, 0, 54, 86))
    assert 0 < ink(render([words(hollow=True, **base)], face), (0, 0, 54, 86)) < filled * 0.6


def test_ordinary_text_still_takes_the_plain_path():
    from apps.card_designs import rendering_rich
    assert not rendering_rich.is_rich(words()) and rendering_rich.is_rich(words(hollow=True))


# --- the certificate seal's ring text is byte-for-byte unchanged --------------------------------------------------------

RING_TEXT_SHA256 = "9e5e27822635724e70bc8f4c3acc8716433ddcc112d7218d7b32f5dfba301e8f"


def test_the_seal_ring_text_function_is_unchanged():
    source = (APP / "rendering_certificate.py").read_text(encoding="utf-8")
    node = next(item for item in ast.walk(ast.parse(source)) if isinstance(item, ast.FunctionDef) and item.name == "_ring_text")
    segment = ast.get_source_segment(source, node).replace("\r\n", "\n")
    assert hashlib.sha256(segment.encode("utf-8")).hexdigest() == RING_TEXT_SHA256

"""Card Studio Canva elements (lane L2): arrowheads and dashes, corner brackets and rings, vector patterns on shapes, bands
and both sides. Pixels are sampled from the PNG the server prints (the same PDF page, rasterised), on BOTH faces."""
import importlib.util
import json
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from apps.card_designs import rendering_pattern, studio_geometry
from apps.card_designs.layout import normalize_document
from apps.card_designs.rendering import RenderContext, render_pdf, render_png

from .conftest import document, layer

REPO = Path(__file__).resolve().parents[4]
FIXTURES = REPO / "backend" / "apps" / "card_designs" / "fixtures"
DPI = 100
PX = DPI / 25.4
INK = "#000000"
FACES = ("front", "back")


def _writer():
    spec = importlib.util.spec_from_file_location("l2_elements", REPO / "scripts" / "export_canva_fixtures" / "l2_elements.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _dump(data):
    return json.dumps(data, indent=1, sort_keys=True) + "\n"


def doc_with(layers, face="front", *, pattern=None, **top):
    base = document([] if face == "back" else layers, **top)
    side = {"layers": layers, **({"pattern": pattern} if pattern else {})}
    if face == "back":
        base = {**base, "back_enabled": True, "back": side}
    elif pattern:
        base["front"] = {**base["front"], "pattern": pattern}
    return normalize_document(base, check_contrast=False)


def image_of(doc, face="front"):
    return Image.open(BytesIO(render_png(doc, RenderContext(), side=face, dpi=DPI))).convert("RGB")


def dark(picture, x_mm, y_mm):
    """True when the pixel at (x, y) mm is clearly inked (the card is white)."""
    return sum(picture.getpixel((int(x_mm * PX), int(y_mm * PX)))) < 300


def line(**extra):
    return layer("shape", 5, 40, 40, 4, shape="line", stroke=INK, fill=None, stroke_mm=1.0, **extra)


def stroke_shape(shape, x=10, y=10, w=12, h=12, **extra):
    return layer("shape", x, y, w, h, shape=shape, stroke=INK, fill=None, stroke_mm=1.0, **extra)


# --- fixtures are written by the code ---------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["canva_pattern_cases.json", "canva_shape_cases.json"])
def test_the_l2_fixtures_match_the_server_code(name):
    assert (FIXTURES / name).read_text(encoding="utf-8") == _dump(_writer().render(name)), \
        "run: python scripts/export_canva_fixtures l2"


def test_the_frozen_legacy_defaults_are_not_rewritable(tmp_path):
    (tmp_path / "legacy_defaults.json").write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit):
        _writer().freeze_legacy_defaults(tmp_path, {})


# --- arrowheads and dashes ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("face", FACES)
def test_an_end_arrow_draws_a_head_at_the_end_only(face):
    plain, arrowed = image_of(doc_with([line()], face), face), image_of(doc_with([line(arrow="end")], face), face)
    assert not dark(plain, 42.5, 42.7) and dark(arrowed, 42.5, 42.7)  # inside the head, outside the 1 mm shaft
    assert not dark(arrowed, 7.5, 42.7) and dark(arrowed, 25, 42)  # nothing at the start; the shaft is still there


@pytest.mark.parametrize("face", FACES)
def test_a_start_arrow_and_both_arrows(face):
    start, both = image_of(doc_with([line(arrow="start")], face), face), image_of(doc_with([line(arrow="both")], face), face)
    assert dark(start, 7.5, 42.7) and not dark(start, 42.5, 42.7)
    assert dark(both, 7.5, 42.7) and dark(both, 42.5, 42.7)


def test_flipping_a_line_swaps_its_arrowhead_end():
    flipped = image_of(doc_with([line(arrow="end", flip_x=True)]))
    assert dark(flipped, 7.5, 42.7) and not dark(flipped, 42.5, 42.7)


@pytest.mark.parametrize("face", FACES)
def test_dashed_and_dotted_lines_have_gaps(face):
    plain = image_of(doc_with([line()], face), face)
    dashed = image_of(doc_with([line(dash="dashed")], face), face)
    dotted = image_of(doc_with([line(dash="dotted")], face), face)
    assert dark(plain, 9, 42)
    assert dark(dashed, 6.5, 42) and not dark(dashed, 9, 42) and dark(dashed, 11, 42)  # 3 mm on, 2 mm off
    assert dark(dotted, 5.2, 42) and not dark(dotted, 6.0, 42)  # round dots one stroke wide, two apart


def test_the_arrow_geometry_is_four_strokes_long_and_never_shorter_than_two_mm():
    thin = studio_geometry.line_geometry(30, 1, 0.3, "end")
    thick = studio_geometry.line_geometry(30, 1, 2.0, "end")
    assert thin["heads"][0][0] == (30.0, 0.5) and thin["heads"][0][1][0] == 28.0  # 2 mm minimum
    assert thick["heads"][0][1][0] == 22.0  # 4 x 2 mm
    assert thick["line"][2] == pytest.approx(30 - 8 * 0.8)  # the shaft stops inside the head
    assert studio_geometry.line_geometry(30, 1, 1, None)["heads"] == []


def test_dash_patterns():
    assert studio_geometry.dash_pattern("dashed", 1) == ([3.0, 2.0], "butt")
    assert studio_geometry.dash_pattern("dotted", 1) == ([0.001, 2.0], "round")
    assert studio_geometry.dash_pattern(None, 1) == ([], "butt")


# --- corner brackets and rings -----------------------------------------------------------------------------------

@pytest.mark.parametrize("face", FACES)
def test_a_bracket_is_a_top_left_corner_and_flips_to_the_others(face):
    top_left = image_of(doc_with([stroke_shape("bracket")], face), face)
    assert dark(top_left, 10.5, 20) and dark(top_left, 20, 10.5)  # the two arms
    assert not dark(top_left, 20, 21.5) and not dark(top_left, 21.5, 20) and not dark(top_left, 16, 16)
    top_right = image_of(doc_with([stroke_shape("bracket", flip_x=True)], face), face)
    assert dark(top_right, 21.5, 20) and not dark(top_right, 10.5, 20)
    bottom_left = image_of(doc_with([stroke_shape("bracket", flip_y=True)], face), face)
    assert dark(bottom_left, 20, 21.5) and not dark(bottom_left, 20, 10.5)
    bottom_right = image_of(doc_with([stroke_shape("bracket", flip_x=True, flip_y=True)], face), face)
    assert dark(bottom_right, 21.5, 12) and dark(bottom_right, 12, 21.5)


@pytest.mark.parametrize("face", FACES)
def test_a_ring_is_an_outlined_circle_that_fills_its_shorter_side(face):
    picture = image_of(doc_with([stroke_shape("ring", w=20, h=20)], face), face)
    assert not dark(picture, 20, 20) and dark(picture, 29.5, 20) and dark(picture, 20, 10.5)
    assert not dark(picture, 10.3, 10.3) and not dark(picture, 31, 20)


def test_an_accent_without_an_outline_uses_its_fill_colour():
    ring = layer("shape", 10, 10, 20, 20, shape="ring", fill=INK, stroke=None, stroke_mm=1.0)
    assert dark(image_of(doc_with([ring])), 29.5, 20)


def test_the_accent_geometry():
    assert studio_geometry.bracket_points(12, 10, 1) == [(0.5, 10), (0.5, 0.5), (12, 0.5)]
    assert studio_geometry.ring_geometry(20, 8, 1) == (10.0, 4.0, 3.5)


# --- patterns ---------------------------------------------------------------------------------------------------

def pattern(kind="dots", **extra):
    return {"kind": kind, "colour": INK, "scale_mm": 4, **extra}


@pytest.mark.parametrize("face", FACES)
def test_a_shape_pattern_is_clipped_to_the_shape(face):
    circle = layer("shape", 5, 5, 30, 30, shape="circle", fill="#FFFFFF", pattern=pattern(thickness_pct=50))
    picture = image_of(doc_with([circle], face), face)
    assert not dark(picture, 7, 7)  # the corner dot lies outside the circle: clipped away
    square = layer("shape", 5, 5, 30, 30, shape="rect", fill="#FFFFFF", pattern=pattern(thickness_pct=50))
    picture = image_of(doc_with([square], face), face)
    assert dark(picture, 7, 7) and not dark(picture, 9, 9)  # a dot at (2, 2) of the box, white between the dots


@pytest.mark.parametrize("face", FACES)
def test_a_side_pattern_prints_above_the_background_below_the_layers(face):
    stripes = pattern("lines", thickness_pct=25)  # horizontal, 1 mm stroke every 4 mm
    cover = layer("shape", 5, 30, 30, 20, shape="rect", fill="#FFFFFF")
    picture = image_of(doc_with([cover], face, pattern=stripes), face)
    assert dark(picture, 45, 8) and not dark(picture, 45, 10)
    assert not dark(picture, 20, 40) and not dark(picture, 20, 48)  # the layer above hides it


@pytest.mark.parametrize("face", FACES)
def test_every_pattern_kind_prints_on_a_band_and_a_side(face):
    for kind in ("dots", "lines", "grid", "crosshatch", "chevron", "waves", "hex"):
        band = layer("band", 5, 5, 40, 20, fill="#FFFFFF", pattern=pattern(kind, thickness_pct=40))
        plain = layer("band", 5, 5, 40, 20, fill="#FFFFFF")
        with_pattern, without = doc_with([band], face), doc_with([plain], face)
        assert image_of(with_pattern, face).tobytes() != image_of(without, face).tobytes(), kind
        assert render_pdf(doc_with([], face, pattern=pattern(kind)), RenderContext()).startswith(b"%PDF")


def test_a_pattern_is_deterministic():
    shape = layer("shape", 5, 5, 40, 40, shape="hexagon", fill="#FFFFFF", pattern=pattern("waves"))
    assert image_of(doc_with([shape])).tobytes() == image_of(doc_with([shape])).tobytes()


def test_a_pattern_follows_the_layer_opacity_and_the_mono_switch():
    half = layer("shape", 5, 5, 30, 30, shape="rect", fill="#FFFFFF", opacity=50, pattern=pattern(thickness_pct=50))
    value = image_of(doc_with([half])).getpixel((int(7 * PX), int(7 * PX)))
    assert 90 < value[0] < 170  # black dots at half opacity on white
    red = layer("shape", 5, 5, 30, 30, shape="rect", fill="#FFFFFF",
                pattern={**pattern(thickness_pct=50), "colour": "#FF0000"})
    assert image_of(doc_with([red], mono=True)).getpixel((int(7 * PX), int(7 * PX))) == (0, 0, 0)


def test_a_pattern_opacity_lightens_it():
    faint = layer("shape", 5, 5, 30, 30, shape="rect", fill="#FFFFFF", pattern=pattern(thickness_pct=50, opacity_pct=50))
    assert 90 < image_of(doc_with([faint])).getpixel((int(7 * PX), int(7 * PX)))[0] < 170


def test_a_gradient_band_prints_its_gradient():
    stops = [{"colour": "#000000", "at": 0, "alpha_pct": 100}, {"colour": "#FFFFFF", "at": 100, "alpha_pct": 100}]
    band = layer("band", 0, 10, 53.98, 10, fill="#006E63",
                 fill_gradient={"type": "linear", "angle_deg": 90, "stops": stops})
    picture = image_of(doc_with([band]))
    assert picture.getpixel((int(3 * PX), int(15 * PX)))[0] < 60 and picture.getpixel((int(50 * PX), int(15 * PX)))[0] > 200


# --- the primitive list -----------------------------------------------------------------------------------------

def test_primitives_are_bounded_for_the_finest_scale_on_a_card():
    for kind in ("dots", "lines", "grid", "crosshatch", "chevron", "waves", "hex"):
        listed = rendering_pattern.primitives({"kind": kind, "colour": INK, "scale_mm": 1.5}, 85.6, 53.98)
        assert 0 < len(listed) <= 6000 * 3, kind


def test_a_dot_grid_and_a_stripe_set():
    dots = rendering_pattern.primitives(pattern(), 8, 8)
    assert [(d["x"], d["y"]) for d in dots] == [(2.0, 2.0), (6.0, 2.0), (2.0, 6.0), (6.0, 6.0)]
    assert rendering_pattern.stroke_mm(pattern(thickness_pct=25)) == 1.0
    stripes = rendering_pattern.primitives(pattern("lines"), 20, 9)
    assert [round(item["y1"]) for item in stripes] == [0, 4, 8]  # horizontal lines every 4 mm


# --- a background image's adjustments are drawn (interface request from lane L3) -------------------------------------

@pytest.mark.parametrize("face", FACES)
def test_a_background_image_takes_its_adjustments(face):
    from .conftest import png, uid
    asset = uid()

    def red_at_centre(adjust):
        background = {"kind": "image", "asset_id": asset, "fit": "cover", "dim_pct": 0, **({"adjust": adjust} if adjust else {})}
        base = document([], background=background)
        if face == "back":
            base = {**base, "back_enabled": True, "back": {"layers": [], "background": background}}
        doc = normalize_document(base, check_contrast=False)
        picture = Image.open(BytesIO(render_png(doc, RenderContext(assets={asset: png()}), side=face, dpi=DPI))).convert("RGB")
        return picture.getpixel((picture.width // 2, picture.height // 2))[0]

    plain, dimmed = red_at_centre(None), red_at_centre({"brightness_pct": 50})
    assert plain > 150 and 70 < dimmed < 110  # the straight image, then half as bright

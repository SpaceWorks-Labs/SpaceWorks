"""Geometry and drawing operations shared with the browser's render parity fixtures."""
import json
import math
from pathlib import Path
from unittest.mock import Mock

import pytest
from reportlab.lib.units import mm

from apps.card_designs import (
    print_export, raster, rendering, rendering_background, rendering_certificate, rendering_layers, rendering_text, sheets, stocks,
    studio_geometry,
)

FIXTURE = Path(__file__).resolve().parents[3] / "apps" / "card_designs" / "fixtures" / "render_parity_cases.json"
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))


def _document(stock):
    width, height = stocks.dimensions(stock)
    return {"front": {"page_width_mm": width, "page_height_mm": height, "layers": [],
                      "background": {"kind": "colour", "colour": "#FFFFFF"}}}


def test_named_stocks_have_the_shared_trim_qr_minimum_and_safe_inset():
    assert set(stocks.STOCKS) == set(CASES["stocks"])
    for key, expected in CASES["stocks"].items():
        assert list(stocks.dimensions(key)) == expected["size_mm"]
        assert stocks.qr_minimum_mm(key) == expected["qr_min"]
        assert stocks.SAFE_AREA_MM == expected["safe_mm"]


@pytest.mark.parametrize("stock, expected", CASES["raster"].items())
def test_the_pdf_rasterises_at_the_300_dpi_stock_size(stock, expected):
    pdf = rendering.render_pdf(_document(stock), rendering.RenderContext())
    assert list(raster.png_size(raster.pdf_page_to_png(pdf))) == expected


@pytest.mark.parametrize("case", CASES["layer_boxes"])
def test_the_layer_rotates_about_its_centre(case, monkeypatch):
    side = _document(case["stock"])["front"]
    canvas, drawer = Mock(), Mock()
    monkeypatch.setitem(rendering_layers.DRAWERS, "shape", drawer)
    layer = case["input"]
    rendering_layers.draw_layer(canvas, {}, side, 0, layer, rendering.RenderContext())
    cx, top_cy = case["center_mm"]
    centre = (cx * mm, (side["page_height_mm"] - top_cy) * mm)
    assert canvas.translate.call_args_list[0].args == pytest.approx(centre)
    assert canvas.translate.call_args_list[1].args == pytest.approx(tuple(-value for value in centre))
    canvas.rotate.assert_called_once_with(case["pdf_rotation"])
    assert drawer.call_args.args[-1] == pytest.approx((layer["x_mm"] * mm,
        (side["page_height_mm"] - layer["y_mm"] - layer["h_mm"]) * mm, layer["w_mm"] * mm, layer["h_mm"] * mm))


@pytest.mark.parametrize("case", CASES["text_fit"], ids=lambda case: case["id"])
def test_plain_text_matches_fit_lines_and_baselines(case, monkeypatch):
    style = case["style"]
    width, height = case["box_pt"]
    expected = case["expected"]
    monkeypatch.setattr(rendering_text, "width", lambda value, _style, size: len(value) * 0.5 * size)
    monkeypatch.setattr(rendering_text, "runs", lambda line, *_: [("test", line)])
    drawn = Mock()
    monkeypatch.setattr(rendering_text, "draw_runs", drawn)
    assert rendering_text.fit(case["text"], style, width, height) == (expected["size_pt"], expected["lines"])
    rendering_text.draw(Mock(), case["text"], style, colour="#000000", x=0, top=0, box_width=width, box_height=height)
    assert [call.args[1][0][1] for call in drawn.call_args_list] == expected["lines"]
    assert [-call.args[3] for call in drawn.call_args_list] == pytest.approx(expected["baselines_pt"])


def test_radial_gradient_uses_the_half_diagonal():
    case = CASES["radial"]
    x, y, radius = studio_geometry.radial_circle({"radius_pct": case["radius_pct"]}, *stocks.STOCKS[case["stock"]])
    assert (x, y) == pytest.approx(case["center_mm"])
    assert radius == pytest.approx(case["radius_mm"], abs=1e-8)
    assert radius * case["px_per_mm"] == pytest.approx(case["radius_px"], abs=1e-8)


def test_the_crop_mark_slug_extends_the_bleed_on_each_edge():
    case = CASES["print_export"]
    page_w, page_h, margin, bleed = print_export.geometry(_document(case["stock"]), case["bleed_mm"], case["crop_marks"])
    assert (page_w / mm, page_h / mm) == pytest.approx(case["page_mm"])
    assert margin / mm == pytest.approx(case["margin_mm"])
    assert bleed / mm == pytest.approx(case["bleed_mm"])
    assert [(side + 2 * bleed / mm) * case["px_per_mm"] for side in stocks.STOCKS[case["stock"]]] == pytest.approx(
        case["bleed_band_px"])


def test_qr_preview_centres_the_quiet_zone_and_draws_the_shared_modules():
    case = CASES["qr_preview"]
    width, height = case["box"]
    canvas = Mock()
    rendering_layers._qr(canvas, {}, {}, 0, {"kind": "verify_qr"}, rendering.RenderContext(preview=True),
                         (0, 0, width, height))
    grid, quiet = case["grid"], case["quiet"]
    assert canvas.rect.call_args_list[0].args == (0, 0, width, height)
    cell = height / grid
    dark = set()
    for call in canvas.rect.call_args_list[1:]:
        x, y, w, h = call.args
        assert (w, h) == pytest.approx((cell, cell))
        col, row = (x - (width - height) / 2) / cell, grid - 1 - y / cell
        assert (col, row) == pytest.approx((round(col), round(row)))
        assert quiet <= col < grid - quiet and quiet <= row < grid - quiet
        dark.add((round(col), round(row)))
    assert dark == {(x, y) for y, row in enumerate(case["rows"]) for x, char in enumerate(row) if char == "1"}


def test_signature_cell_places_rule_and_fitted_text_in_the_shared_bands(monkeypatch):
    f = CASES["signature"]
    canvas, text = Mock(), Mock()
    monkeypatch.setattr(rendering_certificate, "_text", text)
    image = object()
    monkeypatch.setattr("reportlab.lib.utils.ImageReader", lambda _source: image)
    width, height = 120, 80
    layer = {"font_family": "Outfit", "font_weight": 700, "font_size_pt": 7, "align": "center", "colour": "#142C2A",
             "rule": {"colour": "#142C2A", "width_pt": 0.6}}
    info = {"name": "Priya", "title": "Director", "image": b"pixels", "approved": True}  # only an approved signature prints
    rendering_certificate._cell(canvas, {}, layer, info, 0, 0, width, height)
    assert canvas.drawImage.call_args.args[0] is image
    assert canvas.drawImage.call_args.args[1:] == pytest.approx((0, height * (1 - f["image"])))
    assert canvas.drawImage.call_args.kwargs["height"] == pytest.approx(height * f["image"])
    assert canvas.drawImage.call_args.kwargs["anchor"] == "s"
    line_y = height * (1 - f["rule"])
    assert canvas.line.call_args.args == pytest.approx((width * f["rule_inset"], line_y, width * (1 - f["rule_inset"]), line_y))
    name, title = text.call_args_list
    assert (name.args[2], title.args[2]) == ("Priya", "Director")
    assert name.kwargs["top"] == pytest.approx(height * (1 - f["name_top"]))
    assert name.kwargs["box_height"] == pytest.approx(height * f["name_height"])
    assert title.kwargs["top"] == pytest.approx(height * (1 - f["title_top"]))
    assert title.kwargs["box_height"] == pytest.approx(height * (1 - f["title_top"]))
    assert name.args[3]["shrink_to_fit"] is True
    assert name.args[3]["line_height"] == title.args[3]["line_height"] == f["line_height"]
    assert title.args[3]["font_weight"] == f["title_weight"]
    assert title.args[3]["font_size_pt"] == max(f["min_title_pt"], layer["font_size_pt"] * f["title_scale"])


def test_non_square_seal_centres_its_rings_and_uses_the_label_style(monkeypatch):
    g = CASES["seal"]
    canvas, text = Mock(), Mock()
    monkeypatch.setattr(rendering_certificate, "draw", text)
    spec = {"font_family": "Outfit", "font_weight": 700, "font_size_pt": 14, "colour": "#006E63"}
    layer = {"style": "ring", "fill": None, "stroke": "#142C2A", "stroke_mm": 0.6,
             "label": "{{first_name}} {{unknown}}", "label_style": spec}
    cx, cy, radius = 20 * mm, 14 * mm, 14 * mm
    box = (0, 0, 2 * cx, 2 * cy)
    context = rendering.RenderContext(values={"name": "Priya Raman"})
    rendering_certificate.draw_seal(canvas, {}, {}, 0, layer, context, box)
    outer, inner = canvas.circle.call_args_list
    assert outer.args == pytest.approx((cx, cy, radius * g["ring_circle_radius"] - 0.6 * mm * g["stroke_inset"]))
    assert outer.kwargs == {"fill": 0, "stroke": 1}
    assert inner.args == pytest.approx((cx, cy, radius * g["inner_ring_radius"]))
    assert inner.kwargs == {"fill": 0, "stroke": 1}
    assert canvas.setLineWidth.call_args.args == pytest.approx((0.6 * mm * g["keyline_width"],))
    assert text.call_args.args[1] == "Priya "
    style = text.call_args.args[2]
    assert {key: style[key] for key in spec if key != "colour"} == {key: spec[key] for key in spec if key != "colour"}
    assert text.call_args.kwargs["colour"] == spec["colour"]
    canvas.reset_mock()
    rendering_certificate.draw_seal(canvas, {}, {}, 0, {**layer, "stroke": None}, context, box)
    assert canvas.circle.call_count == 1
    assert canvas.circle.call_args.kwargs == {"fill": 0, "stroke": 0}


def test_ring_text_fixture_uses_the_pinned_shrink_values():
    seal = CASES["seal"]
    assert (rendering_certificate.MIN_RING_TEXT_PT, rendering_certificate.RING_TEXT_STEP_PT) == (5.0, 0.25) == (
        seal["min_ring_text_pt"], seal["ring_text_step_pt"])


def test_ring_text_shrinks_and_centres_around_twelve_oclock(monkeypatch):
    g = CASES["seal"]
    canvas, glyph = Mock(), Mock()
    monkeypatch.setattr(rendering_certificate, "runs", lambda char, *_: [("test", char)])
    monkeypatch.setattr(rendering_certificate, "string_width", lambda _part, _font, size: size * 0.8)
    monkeypatch.setattr(rendering_certificate, "draw_runs", glyph)
    count, radius = 40, 50 * mm * g["ring_text_radius"]
    rendering_certificate._ring_text(canvas, {"label_style": {"font_family": "Outfit", "font_weight": 700}},
                                     "W" * count, 0, 0, radius, "#142C2A")
    assert glyph.call_count == count
    size = glyph.call_args.args[-1]
    assert math.degrees(count * 0.8 * size / radius) <= g["ring_text_max_degrees"]
    assert math.degrees(count * 0.8 * (size + g["ring_text_step_pt"]) / radius) > g["ring_text_max_degrees"]
    assert canvas.rotate.call_args_list[0].args[0] == pytest.approx(-canvas.rotate.call_args_list[-1].args[0])
    assert glyph.call_args.args[3] == pytest.approx(radius - size * g["ring_baseline_shift"])


def test_sheets_and_desk_print_use_the_same_trim_size(monkeypatch):
    for paper, expected in CASES["sheets"].items():
        assert sheets.grid(paper, *stocks.CR80) == pytest.approx(expected)
    draw = Mock()
    monkeypatch.setattr(sheets, "draw_side", draw)
    document = _document("cr80-landscape")
    document["back_enabled"] = True
    cards = [(document, rendering.RenderContext())]
    cols, rows, left, top = sheets.grid("a4", *stocks.CR80)
    w, h = stocks.CR80
    paper_h = stocks.PAPERS["a4"][1]
    for side, mirrored, x in (("front", False, left), ("back", True, left + (cols - 1) * w)):
        sheets._page(Mock(), cards, side, cols, rows, left, top, w, h, paper_h, mirror=mirrored, crop_marks=False)
        assert draw.call_args.args[2] == side
        assert draw.call_args.kwargs["origin"] == pytest.approx((x * mm, (paper_h - top - h) * mm))
    sheets._page(Mock(), cards, "front", 1, 1, 0, 0, w, h, h, mirror=False, crop_marks=False)
    assert draw.call_args.kwargs["origin"] == (0, 0)


def test_watermark_size_angle_alpha_and_print_baseline(monkeypatch):
    case = CASES["watermark"]
    canvas = Mock()
    monkeypatch.setattr(rendering_text, "nearest_face", lambda *_: ("Outfit-Bold", frozenset()))
    rendering_background.draw_watermark(canvas, {"watermark": case["input"]}, _document(case["stock"])["front"],
                                        rendering.RenderContext())
    assert canvas.setFont.call_args.args[0] == "Outfit-Bold"
    assert canvas.setFont.call_args.args[1] / mm == pytest.approx(case["size_mm"])
    canvas.rotate.assert_called_once_with(case["pdf_rotation"])
    canvas.setFillAlpha.assert_called_once_with(case["opacity"])
    x, y, text = canvas.drawCentredString.call_args.args
    assert (x, text) == (0, case["input"]["text"])
    assert -y / mm == pytest.approx(case["baseline_below_center_mm"])

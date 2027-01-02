"""Server-derived physical render cases loaded by export_studio_fixtures.py."""
from io import BytesIO
from unittest.mock import Mock, patch


def _document(width, height):
    return {"front": {"page_width_mm": width, "page_height_mm": height}}


def _raster_case(size):
    from reportlab.pdfgen.canvas import Canvas
    from apps.card_designs.raster import pdf_page_to_png, png_size
    from apps.card_designs.rendering import page_size

    output = BytesIO()
    canvas = Canvas(output, pagesize=page_size(_document(*size)))
    canvas.showPage()
    canvas.save()
    return list(png_size(pdf_page_to_png(output.getvalue(), dpi=300)))


def _text_cases():
    from apps.card_designs import rendering_text

    name = "Alexandra Montgomery"
    cases = []
    for key, text, size, box, shrink, valign in (
        ("single-line", name, 11, [100, 14], True, "top"),
        ("room-to-wrap", name, 11, [100, 30], True, "middle"),
        ("no-shrink", name, 11, [100, 14], False, "top"),
        ("paragraphs", "Alexandra\nMontgomery", 11, [100, 30], True, "bottom"),
        ("minimum-ellipsis", "abcdefghij\nklmnopqrst\nuvwxyz", 6, [30, 14], True, "top"),
        ("middle-overflow", "Alexandra\nMontgomery", 6, [100, 5], True, "middle"),
    ):
        layer = {"font_family": "Outfit", "font_weight": 400, "font_size_pt": size, "align": "left",
                 "line_height": 1.15, "shrink_to_fit": shrink, "valign": valign}
        with patch.object(rendering_text, "width", lambda value, _layer, pt: len(value) * 0.5 * pt), \
                patch.object(rendering_text, "runs", lambda *_args: []), \
                patch.object(rendering_text, "draw_runs") as drawn:
            fitted, lines = rendering_text.fit(text, layer, *box)
            rendering_text.draw(Mock(), text, layer, colour="#000000", x=0, top=0, box_width=box[0], box_height=box[1])
        baselines = [round(-call.args[3], 8) for call in drawn.call_args_list]
        cases.append({"id": key, "text": text, "style": layer, "box_pt": box,
                      "expected": {"size_pt": fitted, "lines": lines, "baselines_pt": baselines}})
    return cases


def _layer_box(size, stock):
    from reportlab.lib.units import mm
    from apps.card_designs import rendering_layers

    canvas = Mock()
    layer = {"kind": "shape", "shape": "rect", "x_mm": 10, "y_mm": 10, "w_mm": 20, "h_mm": 10, "rotation": 30}
    with patch.dict(rendering_layers.DRAWERS, {"shape": Mock()}):
        rendering_layers.draw_layer(canvas, {}, _document(*size)["front"], 0, layer, None)
    x, y = canvas.translate.call_args_list[0].args
    return {"stock": stock, "input": layer, "center_mm": [round(x / mm, 8), round(size[1] - y / mm, 8)],
            "pdf_rotation": canvas.rotate.call_args.args[0]}


def _qr_preview():
    from apps.card_designs.rendering import RenderContext
    from apps.card_designs.rendering_layers import _qr

    canvas, grid, box = Mock(), 25, [40, 25]
    _qr(canvas, {}, {}, 0, {"kind": "verify_qr"}, RenderContext(preview=True), (0, 0, *box))
    cell = min(box) / grid
    ox = (box[0] - min(box)) / 2
    dark = {(round((x - ox) / cell), grid - 1 - round(y / cell))
            for (x, y, _w, _h), _ in canvas.rect.call_args_list[1:]}
    return {"box": box, "grid": grid, "quiet": 4,
            "rows": ["".join("1" if (x, y) in dark else "0" for x in range(grid)) for y in range(grid)]}


def _certificate_constants():
    from apps.card_designs import layout_certificate, rendering_certificate as cert

    layer = {"w_mm": 100, "h_mm": 30}
    layout_certificate._signature_row({"slots": [1]}, layer)
    signature = {"image": cert.IMAGE, "rule": cert.RULE, "rule_inset": cert.RULE_INSET,
                 "name_top": round(cert.NAME_TOP, 8), "name_height": round(cert.NAME_HEIGHT, 8), "title_top": cert.NAME,
                 "line_height": cert.SIGNATURE_LEADING, "title_weight": cert.TITLE_WEIGHT, "title_scale": cert.TITLE_SCALE,
                 "min_title_pt": cert.MIN_TITLE_PT, "gap_mm": int(layer["gap_mm"])}
    seal = {"scallops": cert.SCALLOPS, "scallop_vertices": cert.SCALLOP_VERTICES, "scallop_base": cert.SCALLOP_BASE,
            "scallop_amplitude": cert.SCALLOP_AMPLITUDE, "star_points": cert.STAR_POINTS, "star_inner": cert.STAR_INNER,
            "inner_ring_radius": cert.INNER_RING, "ring_text_radius": cert.RING_TEXT_RADIUS,
            "ring_text_size_of_ring_radius": cert.RING_TEXT_SIZE, "ring_text_max_degrees": cert.RING_SPAN_DEG,
            "ring_circle_radius": cert.OUTER_RING, "min_ring_text_pt": int(cert.MIN_RING_TEXT_PT),
            "ring_text_step_pt": cert.RING_TEXT_STEP_PT, "ring_baseline_shift": cert.RING_BASELINE_SHIFT,
            "stroke_inset": cert.STROKE_INSET, "keyline_width": cert.KEYLINE_WIDTH,
            "label_side": cert.LABEL_SIDE, "label_half_height": cert.LABEL_HALF_HEIGHT, "label_line_height": cert.LABEL_LINE_HEIGHT}
    return signature, seal


def _watermark_case(stock, size, text="SPACE WORKS", angle=-30, opacity=10):
    from reportlab.lib.units import mm
    from apps.card_designs import rendering_background, rendering_text
    mark = {"kind": "text", "text": text, "asset_id": None, "colour": "#006E63", "opacity_pct": opacity, "angle_deg": angle}
    canvas = Mock()
    with patch.object(rendering_text, "nearest_face", return_value=("Outfit-Bold", frozenset(range(128)))), \
            patch.object(rendering_text, "runs", return_value=[("Print-NotoSansJP-Bold", text)]), \
            patch.object(rendering_text, "string_width", return_value=42), patch.object(rendering_text, "draw_runs") as drawn:
        rendering_background.draw_watermark(canvas, {"watermark": mark}, _document(*size)["front"], None)
    if drawn.called:
        _canvas, _runs, _x, baseline, font_size = drawn.call_args.args
    else:
        font_size = canvas.setFont.call_args.args[1]
        baseline = canvas.drawCentredString.call_args.args[1]
    return {"stock": stock, "input": mark, "size_mm": round(font_size / mm, 8),
            "baseline_below_center_mm": round(-baseline / mm, 8),
            "pdf_rotation": canvas.rotate.call_args.args[0], "opacity": canvas.setFillAlpha.call_args.args[0]}


def _font_fallback_cases():
    from apps.card_designs.fonts import code_ranges
    from apps.operations import printable_fonts
    from scripts import bundle_cjk_fonts as bundle

    # Use small, deterministic cmaps to pin priority, coverage holes and non-BMP characters across OS font releases.
    cmaps = {"NotoSansJP-Regular.ttf": set(map(ord, "京東𠮷")), "NotoSansKR-Regular.ttf": set(map(ord, "京한")),
             "NotoSansJP-Bold.ttf": set(map(ord, "京東𠮷")), "NotoSansKR-Bold.ttf": set(map(ord, "京한"))}
    manifest = {}
    with patch.object(bundle, "font_cmap", cmaps.__getitem__), patch.object(printable_fonts, "font_cmap", cmaps.__getitem__), \
            patch.object(printable_fonts, "font_paths", return_value=cmaps):
        # The production chain is ordered by face and requested weight. Use that same ordering for the fixture subsets.
        for bold, label in ((False, "regular"), (True, "bold")):
            with patch.object(bundle, "fallback_chain", printable_fonts.fallback_chain.__wrapped__), \
                    patch.object(printable_fonts, "fallback_chain", printable_fonts.fallback_chain.__wrapped__):
                groups = list(bundle.canvas_subsets(bold))
                manifest[label] = [{"id": f"{label}-{index}", "ranges": code_ranges(codes)}
                                   for index, (_filename, codes) in enumerate(groups)]
    cases = []
    for key, text, primary, label in (("latin", "Maker", "Maker", "regular"),
                                      ("covered", "東京", "東京", "regular"),
                                      ("card", "A京京一𠮷한", "A", "regular"),
                                      ("certificate-draft", "東京𠮷한", "東京", "bold")):
        remaining = set(map(ord, text)) - set(map(ord, primary))
        expected = [item["id"] for item in manifest[label] if any(
            start <= code <= end for start, end in item["ranges"] for code in remaining)]
        cases.append({"id": key, "text": text, "primary": code_ranges(map(ord, set(primary))),
                      "weight": 700 if label == "bold" else 400, "expected": expected})
    return {"manifest": manifest, "cases": cases}


def render_parity_cases():
    from reportlab.lib.units import mm
    from apps.card_designs import print_export, sheets, stocks, studio_geometry

    stock = stocks.DEFAULT_STOCK
    size = stocks.STOCKS[stock]
    bleed_mm, px = 3, 5
    page_w, page_h, margin, bleed = print_export.geometry(_document(*size), bleed_mm, True)
    print_case = {"stock": stock, "bleed_mm": bleed_mm, "crop_marks": True, "px_per_mm": px,
                  "page_mm": [round(value / mm, 8) for value in (page_w, page_h)], "margin_mm": round(margin / mm, 8),
                  "bleed_band_px": [round((dimension + 2 * bleed / mm) * px, 8) for dimension in size]}
    radius_pct = 100
    cx, cy, radius = studio_geometry.radial_circle({"radius_pct": radius_pct}, *size)
    radial = {"stock": stock, "radius_pct": radius_pct, "px_per_mm": px,
              "center_mm": [round(cx, 8), round(cy, 8)], "radius_mm": round(radius, 8), "radius_px": round(radius * px, 8)}
    signature, seal = _certificate_constants()
    return {"description": "Card rendering geometry in millimetres unless a field names pixels or points.",
            "stocks": {key: {"size_mm": list(value), "qr_min": int(stocks.qr_minimum_mm(key)), "safe_mm": int(stocks.SAFE_AREA_MM)}
                       for key, value in stocks.STOCKS.items()},
            "raster": {key: _raster_case(stocks.STOCKS[key]) for key in (stock, "a4-portrait", "4x6")},
            "layer_boxes": [_layer_box(size, stock)], "text_fit": _text_cases(), "radial": radial, "print_export": print_case,
            "signature": signature, "seal": seal, "qr_preview": _qr_preview(), "watermark": _watermark_case(stock, size),
            "watermark_cjk": _watermark_case("a4-portrait", stocks.STOCKS["a4-portrait"], "𠮷東京 한글工房", 42, 17),
            "font_fallback": _font_fallback_cases(),
            "sheets": {paper: [round(value, 8) for value in sheets.grid(paper, *size)] for paper in ("a4", "per_card")}}

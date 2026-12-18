"""Curved text (`curve_deg`: one line on an arc), the server half of the shared curve plan.

`curve_plan` is PURE (no canvas, no fonts): the TypeScript twin `curvePlan.ts` computes the same numbers from the same
unit advances, and both are held to `fixtures/curve_plan.json` (glyph positions within 0.01 mm). `draw_curved` measures
with the SAME `face()` resolution as straight text (`rendering_text.runs`), then paints each glyph with
save / translate / rotate.

Geometry. One line; the arc length is the laid-out text width L at size s (glyph advances plus tracking between glyphs),
so the radius is r = L / |sweep| and glyph i, whose centre sits at arc offset u_i from the middle of the text, is placed
at angle t_i = u_i / r on a circle of radius r. A positive sweep arches up (a rainbow: the baseline is the top of the
circle), a negative one smiles (the baseline is the bottom). Shrink-to-fit lowers s in 0.5 pt steps until the arc's chord
and its sagitta plus the line height fit the box. Kerning is not applied (documented, as for outline faces); spans are
flattened to the layer style; text outside the Latin range draws straight (the validator refuses it on save).
Plan units are points, origin at the box's top-left, y DOWN; a glyph is its baseline-centre point and a clockwise angle.
"""
import math

from .rendering_text import MIN_PT

ASCENT, DESCENT = 0.9, 0.25  # of the size: the glyph box a line occupies (the same constants as the rich-text plan)
STEP = 0.5
LATIN_LIMIT = 0x24F


def _extent(radius, sweep):
    """(chord width, sagitta) of the baseline arc for a sweep in radians."""
    half = sweep / 2
    chord = 2 * radius * math.sin(half) if sweep <= math.pi else 2 * radius
    return chord, radius * (1 - math.cos(half))


def curve_plan(glyphs, units, *, sweep_deg, size, tracking, align, valign, box_w, box_h, shrink=True):
    """Place `glyphs` (list of strings) with em advances `units` on an arc. Returns
    {"size", "radius", "width", "height", "glyphs": [{"text", "x", "y", "rot", "w"}]} (rot: clockwise degrees)."""
    sweep = math.radians(abs(sweep_deg))
    sign = 1 if sweep_deg > 0 else -1
    count = len(glyphs)
    if not count or not sweep:
        return {"size": size, "radius": 0.0, "width": 0.0, "height": 0.0, "glyphs": []}
    floor = min(size, MIN_PT)
    while True:
        widths = [unit * size for unit in units]
        length = sum(widths) + (count - 1) * tracking
        radius = length / sweep
        chord, sag = _extent(radius, sweep)
        height = sag + size * (ASCENT + DESCENT)
        if not shrink or size <= floor + 1e-6 or (chord <= box_w + 0.01 and height <= box_h + 0.01):
            break
        size = max(floor, size - STEP)
    cx = {"left": chord / 2, "center": box_w / 2, "right": box_w - chord / 2}[align]
    top = max(0.0, {"top": 0.0, "middle": (box_h - height) / 2, "bottom": box_h - height}[valign])
    edge = top + ASCENT * size  # the baseline of the arc's high point (apex of a rainbow, the ends of a smile)
    placed, at = [], 0.0
    for text, width in zip(glyphs, widths):
        angle = (at + width / 2 - length / 2) / radius
        if sign > 0:
            x, y = cx + radius * math.sin(angle), edge + radius - radius * math.cos(angle)
        else:
            x, y = cx + radius * math.sin(angle), edge + sag - radius + radius * math.cos(angle)
        placed.append({"text": text, "x": round(x, 4), "y": round(y, 4), "rot": round(sign * math.degrees(angle), 4),
                       "w": round(width, 4)})
        at += width + tracking
    return {"size": size, "radius": round(radius, 4), "width": round(chord, 4), "height": round(height, 4),
            "glyphs": placed}


def is_curvable(text):
    """True when every character is in the Latin / Latin-extended range curved text supports."""
    return all(ord(char) <= LATIN_LIMIT for char in text)


def _clusters(text):
    from apps.operations.printable_fonts import clusters
    return list(clusters(text))


def measure(text, family, weight):
    """(glyph clusters, em advance of each) using the face the straight text engine would pick for each glyph."""
    from .rendering_text import runs, string_width
    glyphs = _clusters(text)
    return glyphs, [sum(string_width(part, font, 1.0) for font, part in runs(glyph, family, weight)) for glyph in glyphs]


def paint(canvas, plan, layer, *, colour, x, top, alpha):
    """Paint a plan: fill, hollow (outline only), glyph outline (`stroke`) and a one-copy shadow."""
    from reportlab.lib.colors import HexColor
    from reportlab.lib.units import mm

    from .rendering_text import draw_runs, runs
    stroke = layer.get("stroke") if isinstance(layer.get("stroke"), dict) else None
    hollow = bool(layer.get("hollow"))
    shadow = layer.get("shadow")
    family, weight = layer["font_family"], layer["font_weight"]
    size = plan["size"]

    def glyph(item, dx, dy, *, outline, width=0.0):
        canvas.saveState()
        canvas.translate(x + item["x"] + dx, top - item["y"] - dy)
        canvas.rotate(-item["rot"])
        if outline:
            canvas.setLineWidth(width)
            canvas.setLineJoin(1)
        draw_runs(canvas, runs(item["text"], family, weight), -item["w"] / 2, 0, size, stroke=outline)
        canvas.restoreState()

    if shadow and not hollow:
        canvas.setFillColor(HexColor(shadow["colour"]), alpha=alpha * shadow["opacity_pct"] / 100)
        for item in plan["glyphs"]:
            glyph(item, shadow["dx_mm"] * mm, shadow["dy_mm"] * mm, outline=False)
    if hollow:
        line = stroke["width_pt"] if stroke else 0.8
        canvas.setStrokeColor(HexColor(stroke["colour"] if stroke else colour), alpha=alpha)
        for item in plan["glyphs"]:
            glyph(item, 0, 0, outline=True, width=line)
        return
    if stroke:
        canvas.setStrokeColor(HexColor(stroke["colour"]), alpha=alpha)
        for item in plan["glyphs"]:
            glyph(item, 0, 0, outline=True, width=stroke["width_pt"] * 2)
    canvas.setFillColor(HexColor(colour), alpha=alpha)
    for item in plan["glyphs"]:
        glyph(item, 0, 0, outline=False)


def draw_curved(canvas, text, layer, *, colour, x, top, box_width, box_height):
    """Draw `text` (tags merged, translated and re-cased; spans flattened) on the layer's arc inside its box."""
    from .rendering_text import draw
    text = " ".join(text[:1000].split())
    if not text or not is_curvable(text):
        draw(canvas, text, layer, colour=colour, x=x, top=top, box_width=box_width, box_height=box_height)
        return
    glyphs, units = measure(text, layer["font_family"], layer["font_weight"])
    plan = curve_plan(glyphs, units, sweep_deg=layer["curve_deg"], size=layer["font_size_pt"],
                      tracking=layer.get("tracking_pt", 0), align=layer.get("align", "left"),
                      valign=layer.get("valign", "top"), box_w=box_width, box_h=box_height,
                      shrink=layer.get("shrink_to_fit", True))
    paint(canvas, plan, layer, colour=colour, x=x, top=top, alpha=layer.get("opacity", 100) / 100)

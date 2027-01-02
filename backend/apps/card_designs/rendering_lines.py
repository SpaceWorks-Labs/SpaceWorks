"""Line layers with arrowheads and dashes (`shape: line` + `arrow` / `dash`), and the two accent shapes `bracket` and `ring`.

Contract (fixed by L0): `draw_line(canvas, document, side, index, layer, context, box)` has the signature of every other
layer drawer. `rendering_layers` routes a `shape: line` layer here ONLY when it carries `arrow` or `dash`; a plain line
still goes to `rendering_shapes.draw_shape`, which routes `bracket` / `ring` to `draw_accent`.

The geometry (head size, dash lengths, bracket points, ring radius) comes from `studio_geometry`, the same numbers the
React preview uses (`studioMath.ts`), so print and screen agree. Boxes are in points, y up.
"""
from reportlab.lib.colors import HexColor
from reportlab.lib.units import mm

from .rendering_background import colour_for
from .studio_geometry import bracket_points, dash_pattern, line_geometry, ring_geometry

INK = "#142C2A"


def _stroke_mm(layer):
    return max(0.1, layer.get("stroke_mm", 0.3))


def _colour(document, layer):
    return HexColor(colour_for(document, layer.get("stroke") or layer.get("fill") or INK))


def draw_line(canvas, document, side, index, layer, context, box):
    """A line with optional dashes and arrowheads; `flip_x` swaps which end carries the head."""
    x, y, w, h = box
    sw = _stroke_mm(layer)
    arrow = layer.get("arrow")
    if layer.get("flip_x"):
        arrow = {"start": "end", "end": "start"}.get(arrow, arrow)
    geometry = line_geometry(w / mm, h / mm, sw, arrow)
    top = y + h
    colour, alpha = _colour(document, layer), layer.get("opacity", 100) / 100
    canvas.setStrokeColor(colour, alpha=alpha)
    canvas.setFillColor(colour, alpha=alpha)
    canvas.setLineWidth(sw * mm)
    array, cap = dash_pattern(layer.get("dash"), sw)
    canvas.setLineCap(1 if cap == "round" else 0)
    if array:
        canvas.setDash([value * mm for value in array])
    x1, y1, x2, y2 = geometry["line"]
    canvas.line(x + x1 * mm, top - y1 * mm, x + x2 * mm, top - y2 * mm)
    canvas.setDash()
    canvas.setLineCap(0)
    for head in geometry["heads"]:
        path = canvas.beginPath()
        for position, (px, py) in enumerate(head):
            (path.moveTo if position == 0 else path.lineTo)(x + px * mm, top - py * mm)
        path.close()
        canvas.drawPath(path, stroke=0, fill=1)


def draw_accent(canvas, document, side, index, layer, context, box):
    """`bracket` (a corner accent; flip_x / flip_y turn it to another corner) and `ring` (an outlined circle)."""
    x, y, w, h = box
    sw = _stroke_mm(layer)
    canvas.setStrokeColor(_colour(document, layer), alpha=layer.get("opacity", 100) / 100)
    canvas.setLineWidth(sw * mm)
    if layer["shape"] == "ring":
        cx, cy, radius = ring_geometry(w / mm, h / mm, sw)
        canvas.circle(x + cx * mm, y + h - cy * mm, radius * mm, stroke=1, fill=0)
        return
    path = canvas.beginPath()
    for index_, (px, py) in enumerate(bracket_points(w / mm, h / mm, sw)):
        px = w / mm - px if layer.get("flip_x") else px
        py = h / mm - py if layer.get("flip_y") else py
        (path.moveTo if index_ == 0 else path.lineTo)(x + px * mm, y + h - py * mm)
    canvas.setLineJoin(0)  # a sharp mitre: the corner is the point of the accent
    canvas.drawPath(path, stroke=1, fill=0)

"""Vector patterns (`pattern`: dots, lines, grid, crosshatch, chevron, waves, hex).

One pure function, `primitives(pattern, width_mm, height_mm)`, turns a validated pattern spec into a list of drawing
primitives in millimetres, top-left origin. reportlab draws that list clipped to the box or shape, and the React preview
(`patternSpec.ts`) renders the SAME list as SVG elements (no `<pattern>` element, so the geometry cannot drift). The golden
fixture `fixtures/canva_pattern_cases.json` pins the list; every coordinate is rounded to 3 decimals.

Primitives: {"t": "dot", x, y, r} (filled), {"t": "line", x1, y1, x2, y2} and {"t": "path", points, closed} (stroked).
Spacing is `scale_mm`; stroke width is `scale_mm x thickness_pct`; a dot's radius is the same product.

Contract (fixed by L0). Boxes are in points, y up, exactly like the other drawers' `box`:
- `draw_pattern(canvas, pattern, x, y, w, h, *, mono=False)` draws one pattern clipped to the box (the caller has already
  set the clip path to the shape when it is not a rectangle).
- `draw_side_pattern(canvas, document, side, context)` is called by `rendering.draw_side` ONLY when the side carries a
  `pattern`, after the background and overlay and before the layers.
"""
import math

from reportlab.lib.units import mm

DEFAULT_THICKNESS_PCT = 20
MIN_STROKE_MM = 0.05


def _r(value):
    return round(value, 3) + 0.0  # + 0.0 turns -0.0 into 0.0 so the JSON twin never sees a negative zero


def _line(x1, y1, x2, y2):
    return {"t": "line", "x1": _r(x1), "y1": _r(y1), "x2": _r(x2), "y2": _r(y2)}


def _path(points, closed=False):
    return {"t": "path", "points": [[_r(x), _r(y)] for x, y in points], "closed": closed}


def stroke_mm(pattern):
    return max(MIN_STROKE_MM, round(pattern["scale_mm"] * pattern.get("thickness_pct", DEFAULT_THICKNESS_PCT) / 100, 3))


def _stripes(angle_deg, scale, width, height):
    """Parallel lines `scale` apart through the box; angle 0 = horizontal, turning clockwise on the page."""
    angle = math.radians(angle_deg)
    dx, dy = math.cos(angle), math.sin(angle)
    nx, ny = -dy, dx
    projections = [nx * px + ny * py for px, py in ((0, 0), (width, 0), (0, height), (width, height))]
    reach = math.hypot(width, height)
    return [_line(nx * k * scale - dx * reach, ny * k * scale - dy * reach,
                  nx * k * scale + dx * reach, ny * k * scale + dy * reach)
            for k in range(math.ceil(min(projections) / scale), math.floor(max(projections) / scale) + 1)]


def _grid(scale, width, height):
    return ([_line(k * scale, 0, k * scale, height) for k in range(math.floor(width / scale) + 1)]
            + [_line(0, k * scale, width, k * scale) for k in range(math.floor(height / scale) + 1)])


def _zigzag(scale, width, height):
    columns = 2 * math.ceil(width / scale)
    return [_path([(i * scale / 2, row * scale + (scale / 2 if i % 2 else 0)) for i in range(columns + 1)])
            for row in range(math.ceil(height / scale) + 1)]


def _waves(scale, width, height):
    steps = math.ceil((width + scale) / (scale / 8))
    return [_path([(i * scale / 8, row * scale + scale / 4 * math.sin(math.pi * i / 8)) for i in range(steps + 1)])
            for row in range(math.ceil(height / scale) + 1)]


def _hexagons(scale, width, height):
    radius = scale / math.sqrt(3)
    rows = math.ceil((height + radius) / (1.5 * radius)) + 1
    shapes = []
    for row in range(rows):
        cy, offset = row * 1.5 * radius, scale / 2 if row % 2 else 0
        for column in range(-1, math.ceil(width / scale) + 2):
            cx = column * scale + offset
            shapes.append(_path([(cx + radius * math.cos(math.radians(-90 + 60 * k)),
                                  cy + radius * math.sin(math.radians(-90 + 60 * k))) for k in range(6)], closed=True))
    return shapes


def primitives(pattern, width_mm, height_mm):
    """The primitives of `pattern` over a width x height mm box (see the module docstring)."""
    kind, scale = pattern["kind"], pattern["scale_mm"]
    angle = pattern.get("angle_deg", 0)
    if kind == "dots":
        radius = _r(scale * pattern.get("thickness_pct", DEFAULT_THICKNESS_PCT) / 100)
        return [{"t": "dot", "x": _r((i + 0.5) * scale), "y": _r((j + 0.5) * scale), "r": radius}
                for j in range(math.ceil(height_mm / scale)) for i in range(math.ceil(width_mm / scale))]
    if kind == "lines":
        return _stripes(angle, scale, width_mm, height_mm)
    if kind == "crosshatch":  # two diagonals; `angle_deg` turns the pair
        return _stripes(angle + 45, scale, width_mm, height_mm) + _stripes(angle + 135, scale, width_mm, height_mm)
    if kind == "grid":
        return _grid(scale, width_mm, height_mm)
    if kind == "chevron":
        return _zigzag(scale, width_mm, height_mm)
    if kind == "waves":
        return _waves(scale, width_mm, height_mm)
    return _hexagons(scale, width_mm, height_mm)


def _draw(canvas, pattern, x, y, w, h, *, mono, alpha):
    from reportlab.lib.colors import HexColor
    from .rendering_background import mono as mono_colour
    colour = HexColor(mono_colour(pattern["colour"]) if mono else pattern["colour"])
    opacity = pattern.get("opacity_pct", 100) / 100 * alpha
    width_mm, height_mm = w / mm, h / mm
    top = y + h
    canvas.saveState()
    canvas.setFillColor(colour, alpha=opacity)
    canvas.setStrokeColor(colour, alpha=opacity)
    canvas.setLineWidth(stroke_mm(pattern) * mm)
    canvas.setLineJoin(1)  # round joins keep zigzags and waves clean at any thickness
    canvas.setLineCap(1)
    for item in primitives(pattern, width_mm, height_mm):
        if item["t"] == "dot":
            canvas.circle(x + item["x"] * mm, top - item["y"] * mm, item["r"] * mm, stroke=0, fill=1)
        elif item["t"] == "line":
            canvas.line(x + item["x1"] * mm, top - item["y1"] * mm, x + item["x2"] * mm, top - item["y2"] * mm)
        else:
            path = canvas.beginPath()
            for index, (px, py) in enumerate(item["points"]):
                (path.moveTo if index == 0 else path.lineTo)(x + px * mm, top - py * mm)
            if item["closed"]:
                path.close()
            canvas.drawPath(path, stroke=1, fill=0)
    canvas.restoreState()


def draw_pattern_scaled(canvas, pattern, x, y, w, h, *, mono=False, alpha=1.0):
    """`draw_pattern` for a layer: `alpha` is the layer's own opacity (0-1), multiplied into the pattern's."""
    _draw(canvas, pattern, x, y, w, h, mono=mono, alpha=alpha)


def draw_pattern(canvas, pattern, x, y, w, h, *, mono=False):
    """Draw one pattern clipped by whatever clip the caller set; (x, y, w, h) in points, y up."""
    _draw(canvas, pattern, x, y, w, h, mono=mono, alpha=1.0)


def draw_side_pattern(canvas, document, side, context):
    """The side's pattern over the whole page, clipped to it (nothing when the side has none)."""
    if not side.get("pattern"):
        return
    from .rendering import page_size
    width, height = page_size(document)
    canvas.saveState()
    path = canvas.beginPath()
    path.rect(0, 0, width, height)
    canvas.clipPath(path, stroke=0, fill=0)
    draw_pattern(canvas, side["pattern"], 0, 0, width, height, mono=bool(document.get("mono")))
    canvas.restoreState()

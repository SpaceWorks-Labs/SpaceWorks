"""Side backgrounds (colour, gradient, image with dim), the watermark and the PREVIEW mark.

Backgrounds stop at the trim: there is no bleed (SPEC §3.1). Mono print mode draws
every side on white for laser and thermal printers.
"""
from io import BytesIO

from .contrast import luminance, rgb

PRINT_DPI = 300


def mono(colour):
    return "#000000" if luminance(rgb(colour)) < 0.4 else "#FFFFFF"


def colour_for(document, colour):
    return mono(colour) if document.get("mono") else colour


def _image(canvas, data, x, y, width, height, *, fit, alpha=1.0, grey=False, print_size=False):
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    with Image.open(BytesIO(data)) as source:
        image = source.convert("LA" if grey else "RGBA")
        image.load()
    iw, ih = image.size
    scale = (max if fit == "cover" else min)(width / iw, height / ih)
    dw, dh = iw * scale, ih * scale
    source = _print_sized(image, dw, dh) if print_size else image
    canvas.saveState()
    try:
        path = canvas.beginPath()
        path.rect(x, y, width, height)
        canvas.clipPath(path, stroke=0, fill=0)
        canvas.setFillAlpha(alpha)
        canvas.drawImage(ImageReader(source), x + (width - dw) / 2, y + (height - dh) / 2, width=dw, height=dh,
                         mask="auto")
    finally:
        canvas.restoreState()


def _print_sized(image, width_pt, height_pt):
    """A photo scaled down to 300 dpi of the size it prints at; an opaque one is embedded as JPEG (decision 2241)."""
    from PIL import Image
    ratio = max(width_pt / image.width, height_pt / image.height) * PRINT_DPI / 72
    if ratio < 1:
        image = image.resize((max(1, round(image.width * ratio)), max(1, round(image.height * ratio))), Image.LANCZOS)
    if image.getchannel("A").getextrema()[0] < 255:
        return image
    buffer = BytesIO()
    image.convert("L" if image.mode == "LA" else "RGB").save(buffer, "JPEG", quality=88)
    buffer.seek(0)
    return buffer


def draw_image(canvas, data, x, y, width, height, *, fit="contain", alpha=1.0, grey=False, print_size=False):
    """Draw image bytes into a box; unreadable bytes draw nothing rather than failing a card."""
    if not data:
        return False
    try:
        _image(canvas, data, x, y, width, height, fit=fit, alpha=alpha, grey=grey, print_size=print_size)
    except Exception:
        return False
    return True


def paint_gradient(canvas, spec, width, height):
    """A linear or radial gradient across the box (0, 0, width, height) in points; CSS angle convention."""
    from reportlab.lib.colors import HexColor
    from .studio_geometry import gradient_line, radial_circle
    colours = [HexColor(stop["colour"]) for stop in spec["stops"]]
    positions = [stop["at"] / 100 for stop in spec["stops"]]
    if spec["type"] == "radial":
        cx, cy, radius = radial_circle(spec, width, height)
        canvas.radialGradient(cx, height - cy, radius, colours, positions, extend=True)
        return
    x0, y0, x1, y1 = gradient_line(spec, width, height)
    canvas.linearGradient(x0, height - y0, x1, height - y1, colours, positions, extend=True)


def draw_background_image(canvas, background, data, width, height):
    """Uploaded background: fit, zoom, focal point and blur (blur_mm) through the effects raster when asked for."""
    if not data:
        return
    plain = (background.get("fit", "cover") in ("cover", "contain") and not background.get("zoom")
             and "focal_x_pct" not in background and "focal_y_pct" not in background and not background.get("blur_mm")
             and not background.get("adjust"))
    if plain:
        draw_image(canvas, data, 0, 0, width, height, fit=background.get("fit", "cover"))
        return
    from reportlab.lib.units import mm
    from .rendering_media import blurred_background
    composed = blurred_background(data, background, width / mm, height / mm)
    if composed is not None:
        from reportlab.lib.utils import ImageReader
        canvas.drawImage(ImageReader(composed), 0, 0, width=width, height=height, mask="auto")


def draw_overlay(canvas, document, side):
    """The side's gradient overlay (stops carry alpha), laid over the background and under the layers."""
    overlay = side.get("overlay")
    if not overlay or document.get("mono"):
        return
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader
    from .rendering_media import overlay_image
    width, height = side["page_width_mm"], side["page_height_mm"]
    canvas.drawImage(ImageReader(overlay_image(overlay, width, height)), 0, 0, width=width * mm, height=height * mm,
                     mask="auto")


def draw_background(canvas, document, side, context):
    from reportlab.lib.colors import HexColor
    from reportlab.lib.units import mm
    width, height = side["page_width_mm"] * mm, side["page_height_mm"] * mm
    background = side["background"]
    if document.get("mono"):
        canvas.setFillColor(HexColor("#FFFFFF"))
        canvas.rect(0, 0, width, height, fill=1, stroke=0)
        return
    kind = background["kind"]
    if kind == "gradient":
        paint_gradient(canvas, background, width, height)
        return
    fill = background.get("colour") if kind == "colour" else background.get("fallback", "#FFFFFF")
    canvas.setFillColor(HexColor(fill))
    canvas.rect(0, 0, width, height, fill=1, stroke=0)
    if kind == "image":
        draw_background_image(canvas, background, context.assets.get(background["asset_id"]), width, height)
        if background.get("dim_pct"):
            canvas.saveState()
            canvas.setFillColor(HexColor("#000000"))
            canvas.setFillAlpha(background["dim_pct"] / 100)
            canvas.rect(0, 0, width, height, fill=1, stroke=0)
            canvas.restoreState()


def draw_watermark(canvas, document, side, context):
    from reportlab.lib.colors import HexColor
    from reportlab.lib.units import mm
    mark = document.get("watermark") or {}
    if mark.get("kind", "none") == "none":
        return
    width, height = side["page_width_mm"] * mm, side["page_height_mm"] * mm
    alpha = mark["opacity_pct"] / 100
    if mark["kind"] == "image":
        draw_image(canvas, context.assets.get(mark["asset_id"]), width * 0.15, height * 0.15, width * 0.7,
                   height * 0.7, alpha=alpha, grey=document.get("mono", False))
        return
    from .rendering_text import draw_runs, nearest_face, runs, string_width, visual
    found = nearest_face("Outfit", 700)
    canvas.saveState()
    canvas.translate(width / 2, height / 2)
    canvas.rotate(-mark["angle_deg"])
    canvas.setFillColor(HexColor(colour_for(document, mark["colour"])))
    canvas.setFillAlpha(alpha)
    text = mark["text"]
    size = min(width / max(4, len(text)) * 1.6, height * 0.4)
    baseline = -size / 3
    if text.isascii() or (found and all(ord(char) in found[1] for char in text)):
        canvas.setFont(found[0] if found else "Helvetica-Bold", size)
        canvas.drawCentredString(0, baseline, text)
    else:
        items = runs(visual(text), "Outfit", 700)
        advance = sum(string_width(part, font, size) for font, part in items)
        draw_runs(canvas, items, -advance / 2, baseline, size)
    canvas.restoreState()


def draw_preview_mark(canvas, side, label):
    from reportlab.lib.colors import HexColor
    from reportlab.lib.units import mm
    width, height = side["page_width_mm"] * mm, side["page_height_mm"] * mm
    canvas.saveState()
    canvas.translate(width / 2, height / 2)
    canvas.rotate(20)
    canvas.setFillColor(HexColor("#B91C1C"))
    canvas.setFillAlpha(0.35)
    canvas.setFont("Helvetica-Bold", min(width / 8, 28))
    canvas.drawCentredString(0, 0, label)
    canvas.restoreState()

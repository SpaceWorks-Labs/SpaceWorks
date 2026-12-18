"""Canva-class additions to the closed v3 document (plan CARD-STUDIO-CANVA, section 2.0).

Every key here is OPTIONAL and SPARSE: a value equal to its default (and an empty object) is omitted from the
normalised output, so a document written before these keys normalises exactly as it always did (the frozen
`fixtures/canva_legacy_docs.json` guards that) and the version stays 3. The validators return plain values and raise
`ValidationError`; `layout_layers` / `layout_studio` / `layout` call them from one-line hooks.

| key                                   | where                                              |
|---------------------------------------|----------------------------------------------------|
| text_case, curve_deg, hollow          | text and data_field layers (text_case also a span) |
| adjust, alt                           | image and photo layers (adjust also a background image) |
| filter, duotone_dark, duotone_light   | image layers (a photo already had them)            |
| alt                                   | logo and icon layers too                           |
| arrow, dash                           | shape layers whose shape is `line`                 |
| pattern                               | shape and band layers, and a side                  |
| fill_gradient                         | band layers (a shape already had it)               |
| flip_x, flip_y                        | logo and band layers (others already had them)     |
| shapes `bracket`, `ring`              | shape layers                                       |

`COLOUR_PATHS` lists every colour-bearing dotted path of a document; the TS colour tools are tested against its JSON export
(`fixtures/colour_paths.json`) and a test AST-scans the validators so a new colour key cannot escape it.
"""
import unicodedata

from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from . import layout_studio as studio

TEXT_CASES = ("upper", "lower", "title")
TEXT_KEYS = {"text_case", "curve_deg", "hollow"}
CURVE_LIMIT_DEG = 270
LATIN_LIMIT = 0x24F  # the same Latin / Latin-extended range the certificate seal's ring text is limited to
MAX_ALT = 120
ADJUST_DEFAULTS = {"brightness_pct": 100, "contrast_pct": 100, "saturation_pct": 100, "blur_mm": 0}
ADJUST_MAX = {"brightness_pct": 200, "contrast_pct": 200, "saturation_pct": 200, "blur_mm": 4}
FILTERS = ("none", "grey", "duotone")
ARROWS = ("start", "end", "both")
DASHES = ("dashed", "dotted")
NEW_SHAPES = ("bracket", "ring")
PATTERN_KINDS = ("dots", "lines", "grid", "crosshatch", "chevron", "waves", "hex")
PATTERN_KEYS = {"kind", "colour", "scale_mm", "thickness_pct", "angle_deg", "opacity_pct"}
ANGLED_PATTERNS = ("lines", "crosshatch")  # angle_deg is meaningful (and kept) only for these
MAX_PATTERN_PRIMITIVES = 6000
# All patterns on ONE side together (layers and the side pattern): a print PDF with bleed draws a side nine times.
MAX_SIDE_PATTERN_PRIMITIVES = 12000
# Allow-list additions, merged by layout_layers.
IMAGE_KEYS = {"adjust", "alt"}
IMAGE_ONLY_KEYS = {"filter", "duotone_dark", "duotone_light"}  # an image layer; a photo layer already allowed them
LINE_KEYS = {"arrow", "dash"}
FLIP_KEYS = {"flip_x", "flip_y"}

# Colour-bearing paths, relative to a side. `[]` marks a list. Kinds are the layer kinds that can carry the key.
SIDE_COLOUR_PATHS = {
    "background.colour": (), "background.fallback": (), "background.stops[].colour": (),
    "overlay.stops[].colour": (), "pattern.colour": (),
    "layers[].colour": ("text", "data_field", "perforation", "icon", "signature", "signature_row", "certificate_id"),
    "layers[].fill": ("shape", "band", "seal"),
    "layers[].stroke": ("shape", "seal"),
    "layers[].stroke.colour": ("text", "data_field"),
    "layers[].fill_gradient.stops[].colour": ("shape", "band"),
    "layers[].shadow.colour": ("text", "data_field", "image", "photo", "shape", "band"),
    "layers[].outline.colour": ("image", "photo"),
    "layers[].highlight.colour": ("text", "data_field"),
    "layers[].underline.colour": ("text", "data_field"),
    "layers[].spans[].colour": ("text",),
    "layers[].duotone_dark": ("photo", "image"), "layers[].duotone_light": ("photo", "image"),
    "layers[].pattern.colour": ("shape", "band"),
    "layers[].rule.colour": ("signature", "signature_row"),
    "layers[].ring_text_colour": ("seal",), "layers[].label_style.colour": ("seal",),
}
COLOUR_PATHS = ("watermark.colour",) + tuple(f"{side}.{path}" for side in ("front", "back") for path in SIDE_COLOUR_PATHS)
COLOUR_PATH_KINDS = {f"{side}.{path}": kinds for side in ("front", "back") for path, kinds in SIDE_COLOUR_PATHS.items()
                     if kinds}


def effective_case(row):
    """The case an engine applies to a layer or span dict: `text_case` wins over the legacy `uppercase` flag."""
    return row.get("text_case") or ("upper" if row.get("uppercase") else None)


def case_value(value, field="text_case"):
    if value is None:
        return None
    if value not in TEXT_CASES:
        raise ValidationError({field: gettext("Text case is upper, lower or title.")})
    return value


def text_keys(value, row):
    """text_case, curve_deg, hollow on a text or data_field layer (`row` already carries its validated `text`)."""
    case = case_value(value.get("text_case"))
    if case:
        row["text_case"] = case
    if value.get("curve_deg") is not None:
        curve = studio.num(value["curve_deg"], -CURVE_LIMIT_DEG, CURVE_LIMIT_DEG, "curve_deg")
        if curve:
            row["curve_deg"] = curve
            if any(ord(char) > LATIN_LIMIT for char in row.get("text", "")):
                raise ValidationError({"curve_deg": gettext("Curved text is Latin letters only.")})
    if value.get("hollow") is not None and studio.flag(value["hollow"], "hollow"):
        row["hollow"] = True


def adjust(value, field="adjust"):
    """{brightness_pct, contrast_pct, saturation_pct (0-200, 100 = none), blur_mm (0-4)} -> sparse dict, or None."""
    if value is None:
        return None
    studio.closed(value, set(ADJUST_DEFAULTS), field)
    result = {}
    for key, default in ADJUST_DEFAULTS.items():
        number = studio.num(value.get(key, default), 0, ADJUST_MAX[key], field)
        if number != default:
            result[key] = number
    return result or None


_ALT_REFUSED = {"Cc", "Cf", "Zl", "Zp"}  # controls (C0, DEL, C1), bidi and zero-width formatting, line and paragraph separators


def side_pattern_budget(side):
    """Refuse a normalised side whose patterns together would draw more than `MAX_SIDE_PATTERN_PRIMITIVES` primitives
    (the per-pattern check alone lets 60 patterned layers each pass)."""
    from .rendering_pattern import primitives
    total = 0
    if side.get("pattern"):
        total += len(primitives(side["pattern"], side["page_width_mm"], side["page_height_mm"]))
    for item in side["layers"]:
        if item.get("pattern"):
            total += len(primitives(item["pattern"], item["w_mm"], item["h_mm"]))
        if total > MAX_SIDE_PATTERN_PRIMITIVES:
            raise ValidationError({"layers": gettext("Too many patterns on this side.")})


def alt(value, row):
    """Alternative text for the on-screen preview and assistive tech; never printed."""
    if value.get("alt") is None:
        return
    text = value["alt"]
    if not isinstance(text, str) or any(unicodedata.category(char) in _ALT_REFUSED for char in text):
        raise ValidationError({"alt": gettext("Alt text is plain text.")})
    text = text.strip()
    if len(text) > MAX_ALT:
        raise ValidationError({"alt": gettext('Alt text is at most {limit} characters.').format(limit=MAX_ALT)})
    if text:
        row["alt"] = text


def image_keys(value, row, *, filters):
    """`adjust` and `alt` on an image or photo layer; `filters` adds the grey/duotone filter an image layer now takes."""
    clean = adjust(value.get("adjust"))
    if clean:
        row["adjust"] = clean
    alt(value, row)
    if not filters:
        return
    kind = value.get("filter", "none")
    if kind not in FILTERS:
        raise ValidationError({"filter": gettext("Image filters are none, greyscale or duotone.")})
    if kind != "none":
        row["filter"] = kind
    if kind == "duotone":
        row["duotone_dark"] = studio.hexc(value.get("duotone_dark", "#142C2A"), "duotone_dark")
        row["duotone_light"] = studio.hexc(value.get("duotone_light", "#DFFF8F"), "duotone_light")


def flips(value, row):
    for key in sorted(FLIP_KEYS):
        if key in value and studio.flag(value[key], key):
            row[key] = True


def pattern(value, width_mm, height_mm, field="pattern"):
    """A vector pattern spec -> sparse dict (or None). `width_mm` x `height_mm` is the area it covers; the primitive
    estimate (area / scale^2) is refused above `MAX_PATTERN_PRIMITIVES` so PDF size and render time stay bounded."""
    if value is None:
        return None
    studio.closed(value, PATTERN_KEYS, field)
    kind = value.get("kind")
    if kind not in PATTERN_KINDS:
        raise ValidationError({field: gettext("A pattern is dots, lines, grid, crosshatch, chevron, waves or hex.")})
    result = {"kind": kind, "colour": studio.hexc(value.get("colour"), field),
              "scale_mm": studio.num(value.get("scale_mm"), 1.5, 20, field)}
    if width_mm * height_mm / result["scale_mm"] ** 2 > MAX_PATTERN_PRIMITIVES:
        raise ValidationError({field: gettext("Pattern too fine for this size.")})
    for key, low, high, default in (("thickness_pct", 5, 50, 20), ("angle_deg", 0, 180, 0), ("opacity_pct", 5, 100, 100)):
        number = studio.num(value.get(key, default), low, high, field)
        if number != default and (key != "angle_deg" or kind in ANGLED_PATTERNS):
            result[key] = number
    return result


def shape_keys(kind, value, row):
    """Canva keys of a `shape` or `band` layer (`row["shape"]` is set for a shape): arrow, dash, pattern, band
    gradient and flips."""
    if value.get("arrow") is not None or value.get("dash") is not None:
        if row.get("shape") != "line":
            raise ValidationError({"layers": gettext("Arrowheads and dashes are for line shapes.")})
        if value.get("arrow") is not None:
            if value["arrow"] not in ARROWS:
                raise ValidationError({"arrow": gettext("An arrowhead is at the start, the end or both.")})
            row["arrow"] = value["arrow"]
        if value.get("dash") is not None:
            if value["dash"] not in DASHES:
                raise ValidationError({"dash": gettext("A line is solid, dashed or dotted.")})
            row["dash"] = value["dash"]
    if value.get("pattern") is not None:
        if row.get("shape") == "line":
            raise ValidationError({"layers": gettext("A line has no inside to pattern.")})
        row["pattern"] = pattern(value["pattern"], row["w_mm"], row["h_mm"])
    if kind == "band":
        if value.get("fill_gradient") is not None:
            row["fill_gradient"] = studio.gradient(value["fill_gradient"], "fill_gradient", alpha=True)
        flips(value, row)

"""Brand colours drawn from the space logo (CARD-STUDIO-CANVA B2), with WCAG AA hints.

The logo is read through `images.read_public_image` (already re-encoded, pixel-capped and at most 800 px), then
downscaled to 128 px, its transparent and near-white pixels dropped, median-cut to 8 colours, ranked by how many
pixels they cover, and near-duplicates (RGB distance < 40) merged. At most 6 survive. Each carries its contrast as
text on white and on the dark card ink, so the designer can say "AA on white" without a second round trip.

Fail safe: a missing logo, a storage error, a hostile image (decompression bomb, truncated, not an image) or any
decoder surprise returns `[]` and is logged, never raised: the brand kit still loads. Results are cached for an hour
per logo key (a new upload gets a new key, so the cache never serves a stale logo).
"""
import logging
import math
import warnings
from io import BytesIO

from django.core.cache import cache

from .contrast import MINIMUM_RATIO, ratio, rgb, to_hex

logger = logging.getLogger(__name__)

MAX_COLOURS = 6
MERGE_DISTANCE = 40
SAMPLE_EDGE = 128
MAX_PIXELS = 16_000_000  # the same ceiling `images.normalise` applies to PNG/WebP
CACHE_SECONDS = 3600
WHITE = (255, 255, 255)
DARK = (0x14, 0x2C, 0x2A)  # the card ink (#142C2A) every built-in look prints dark text in


def _near_white(colour):
    return min(colour) >= 245


def _decode(data):
    """-> a small RGBA image, or None when the bytes are not a safe, readable picture."""
    from PIL import Image
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as picture:
                if picture.width * picture.height > MAX_PIXELS:
                    return None
                image = picture.convert("RGBA")
    except (OSError, ValueError, SyntaxError, MemoryError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        return None
    image.thumbnail((SAMPLE_EDGE, SAMPLE_EDGE), Image.Resampling.NEAREST)  # nearest: no blended edge colours
    return image


def _ranked(image):
    """[(count, (r, g, b))] for the opaque, non-white pixels, most common first."""
    from PIL import Image
    pixels = [(r, g, b) for r, g, b, a in image.getdata() if a >= 128 and not _near_white((r, g, b))]
    if not pixels:
        return []
    strip = Image.new("RGB", (len(pixels), 1))
    strip.putdata(pixels)
    reduced = strip.quantize(colors=8, method=Image.Quantize.MEDIANCUT)
    palette = reduced.getpalette() or []
    found = []
    for count, index in reduced.getcolors() or []:
        found.append((count, tuple(palette[index * 3:index * 3 + 3])))
    return sorted(found, key=lambda row: (-row[0], row[1]))


def _distance(first, second):
    return math.dist(first, second)


def palette_from_png(data, limit=MAX_COLOURS):
    """The dominant colours of a picture as `#RRGGBB` strings, most prominent first. Never raises."""
    if limit <= 0:
        return []
    try:
        image = _decode(data)
        if image is None:
            return []
        kept = []
        for _count, colour in _ranked(image):
            if all(_distance(colour, other) >= MERGE_DISTANCE for other in kept):
                kept.append(colour)
            if len(kept) >= limit:
                break
        return [to_hex(colour) for colour in kept]
    except Exception:  # noqa: BLE001 - fail safe by design: the brand kit must load whatever the logo holds
        logger.warning("card brand palette: could not read the logo", exc_info=True)
        return []


def with_hints(hexes):
    """[{hex, ratio_on_white, ratio_on_dark, aa_text_on_white, aa_text_on_dark}] (ratios to 2 decimals)."""
    rows = []
    for value in hexes:
        colour = rgb(value)
        on_white, on_dark = ratio(colour, WHITE), ratio(colour, DARK)
        rows.append({"hex": value, "ratio_on_white": round(on_white, 2), "ratio_on_dark": round(on_dark, 2),
                     "aa_text_on_white": on_white >= MINIMUM_RATIO, "aa_text_on_dark": on_dark >= MINIMUM_RATIO})
    return rows


def logo_colours(space):
    """The space logo's colours with AA hints; `[]` without a logo or on any failure."""
    key = getattr(space, "logo_key", "") or ""
    if not key:
        return []
    cache_key = f"card-brand-palette:{key}"
    try:
        cached = cache.get(cache_key)
    except Exception:  # noqa: BLE001 - a cache outage only costs a recompute
        cached = None
    if cached is not None:
        return cached
    from .images import read_public_image
    data = read_public_image(key)
    if data is None:
        return []  # not cached: a storage blip must not hide the logo for an hour
    rows = with_hints(palette_from_png(data))
    try:
        cache.set(cache_key, rows, CACHE_SECONDS)
    except Exception:  # noqa: BLE001
        logger.warning("card brand palette: cache write failed", exc_info=True)
    return rows

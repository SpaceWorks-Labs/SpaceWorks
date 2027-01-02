"""Image adjustments (`adjust`: brightness, contrast, saturation, blur) on the raster path.

These are the CSS Filter Effects functions written out as explicit arithmetic, applied in the CSS order
`brightness() contrast() saturate() blur()`, so the designer preview (`imageAdjust.ts`, a CSS `filter` string) and the
PDF / PNG agree to within +-2/255 per channel (`fixtures/image_adjust.json` holds the numeric tolerance cases; both
twins are tested against it):

* brightness b = pct/100:  v' = clamp(v * b)
* contrast   c = pct/100:  v' = clamp(c * (v - 0.5) + 0.5)                 (the pivot is 128, not the image mean)
* saturate   s = pct/100:  the CSS matrix below on straight (unpremultiplied) RGB, clamped
      R' = (0.213 + 0.787 s) R + (0.715 - 0.715 s) G + (0.072 - 0.072 s) B
      G' = (0.213 - 0.213 s) R + (0.715 + 0.285 s) G + (0.072 - 0.072 s) B
      B' = (0.213 - 0.213 s) R + (0.715 - 0.715 s) G + (0.072 + 0.928 s) B
* blur       sigma = blur_mm * dpi / 25.4 pixels, Gaussian, on premultiplied alpha with a transparent surround so the
  edge fades exactly as a browser blurs an element (PIL `ImageEnhance.Color` is NOT the CSS saturate matrix; not used).

Alpha is untouched by the three colour steps. A missing key is its default (100, 100, 100, 0): the step is skipped.
"""
import math


def saturate_matrix(factor):
    """The CSS `saturate(factor)` matrix as the 12 numbers `Image.convert("RGB", matrix)` takes."""
    s = factor
    rows = ((0.213 + 0.787 * s, 0.715 - 0.715 * s, 0.072 - 0.072 * s),
            (0.213 - 0.213 * s, 0.715 + 0.285 * s, 0.072 - 0.072 * s),
            (0.213 - 0.213 * s, 0.715 - 0.715 * s, 0.072 + 0.928 * s))
    return tuple(value for row in rows for value in (*row, 0.0))


def tone_table(brightness, contrast):
    """256-entry table of brightness then contrast (factors, 1 = none) for one channel."""
    clamp = lambda value: min(1.0, max(0.0, value))  # noqa: E731
    return [round(255 * clamp(contrast * (clamp(level / 255 * brightness) - 0.5) + 0.5)) for level in range(256)]


def blur_alpha_aware(image, sigma):
    """Gaussian blur of an RGBA image on premultiplied alpha; the surround is transparent, so edges fade."""
    from PIL import Image, ImageFilter
    pad = math.ceil(sigma * 3)
    padded = Image.new("RGBA", (image.width + 2 * pad, image.height + 2 * pad), (0, 0, 0, 0))
    padded.paste(image, (pad, pad))
    blurred = padded.convert("RGBa").filter(ImageFilter.GaussianBlur(sigma)).convert("RGBA")
    return blurred.crop((pad, pad, pad + image.width, pad + image.height))


def adjust_image(image, adjust, *, dpi=300.0):
    """`image` (PIL, any mode) with the sparse `adjust` dict applied; an empty or missing dict returns it unchanged."""
    if not adjust:
        return image
    from PIL import Image
    rgba = image.convert("RGBA")
    alpha = rgba.getchannel("A")
    rgb = rgba.convert("RGB")
    brightness, contrast = adjust.get("brightness_pct", 100) / 100, adjust.get("contrast_pct", 100) / 100
    if brightness != 1 or contrast != 1:
        rgb = rgb.point(tone_table(brightness, contrast) * 3)
    saturation = adjust.get("saturation_pct", 100) / 100
    if saturation != 1:
        rgb = rgb.convert("RGB", saturate_matrix(saturation))
    result = Image.merge("RGBA", (*rgb.split(), alpha))
    if adjust.get("blur_mm"):
        result = blur_alpha_aware(result, adjust["blur_mm"] * dpi / 25.4)
    return result

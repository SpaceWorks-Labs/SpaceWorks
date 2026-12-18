"""Lane L3 image engine on the server: brightness / contrast / saturation / blur in CSS order with explicit matrices,
the numeric tolerance fixture the browser preview is held to, a grey filter on an image layer, background adjust,
rounded corners and shadow still working with it, PDF/PNG identity, and all of it on the back face too."""
import json
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from apps.card_designs import layout_canva, rendering_adjust, rendering_media
from apps.card_designs.layout import normalize_document
from apps.card_designs.rendering import RenderContext, render_png

from .conftest import document, layer, png, uid

APP = Path(layout_canva.__file__).parent
FACES = ("front", "back")
MM = 300 / 25.4
FIXTURE = json.loads((APP / "fixtures" / "image_adjust.json").read_text(encoding="utf-8"))
RED = (200, 40, 40, 255)


def swatch(colour=RED, size=(40, 40)):
    return png(size, colour)


def doc_of(layers, face, **top):
    base = document([] if face == "back" else layers, **top)
    if face == "back":
        base = {**base, "back_enabled": True, "back": {"layers": layers}}
    return normalize_document(base, check_contrast=False)


def render(layers, face, assets, **top):
    return render_png(doc_of(layers, face, **top), RenderContext(assets=assets, values={"name": "A B"}), side=face)


def pixel(data, x_mm, y_mm):
    return Image.open(BytesIO(data)).convert("RGB").getpixel((round(x_mm * MM), round(y_mm * MM)))


def pic(asset, **extra):
    return layer("image", 10, 10, 30, 30, asset_id=asset, fit="cover", **extra)


def clamp(value):
    return min(1.0, max(0.0, value))


def reference(rgb, brightness=100, contrast=100, saturation=100):
    """The CSS Filter Effects formulas, written independently of the module under test (floats, 0-255 in and out)."""
    channels = [clamp(value / 255 * brightness / 100) for value in rgb]
    channels = [clamp(contrast / 100 * (value - 0.5) + 0.5) for value in channels]
    s = saturation / 100
    r, g, b = channels
    channels = [clamp((0.213 + 0.787 * s) * r + (0.715 - 0.715 * s) * g + (0.072 - 0.072 * s) * b),
                clamp((0.213 - 0.213 * s) * r + (0.715 + 0.285 * s) * g + (0.072 - 0.072 * s) * b),
                clamp((0.213 - 0.213 * s) * r + (0.715 - 0.715 * s) * g + (0.072 + 0.928 * s) * b)]
    return [round(value * 255) for value in channels]


# --- the formulas ------------------------------------------------------------------------------------------------------

def test_the_golden_fixture_matches_the_engine_and_holds_a_tolerance():
    assert FIXTURE["tolerance"] == 2
    for case in FIXTURE["cases"]:
        image = Image.new("RGBA", (len(case["pixels"]), 1))
        image.putdata([tuple(pixel) for pixel in case["pixels"]])
        out = rendering_adjust.adjust_image(image, case["adjust"])
        assert [list(out.getpixel((x, 0))) for x in range(image.width)] == case["expected"], case["id"]


def test_every_fixture_pixel_is_within_tolerance_of_the_independent_css_formulas():
    for case in FIXTURE["cases"]:
        for source, expected in zip(case["pixels"], case["expected"]):
            want = reference(source[:3], case["adjust"].get("brightness_pct", 100), case["adjust"].get("contrast_pct", 100),
                             case["adjust"].get("saturation_pct", 100))
            assert all(abs(a - b) <= FIXTURE["tolerance"] for a, b in zip(want, expected[:3])), (case["id"], source)
            assert expected[3] == source[3]  # alpha is never touched by the colour steps


def test_the_order_is_brightness_then_contrast_then_saturation():
    image = Image.new("RGBA", (1, 1), (160, 90, 40, 255))
    both = rendering_adjust.adjust_image(image, {"brightness_pct": 170, "contrast_pct": 60}).getpixel((0, 0))
    brightness_first = reference((160, 90, 40), 170, 60)
    contrast_first = [round(clamp(1.7 * clamp(0.6 * (v / 255 - 0.5) + 0.5)) * 255) for v in (160, 90, 40)]
    assert all(abs(a - b) <= 1 for a, b in zip(both[:3], brightness_first)) and brightness_first != contrast_first


def test_saturation_zero_is_the_css_luminance_grey_not_pil_enhance():
    out = rendering_adjust.adjust_image(Image.new("RGBA", (1, 1), (200, 40, 40, 255)), {"saturation_pct": 0}).getpixel((0, 0))
    luma = 0.213 * 200 + 0.715 * 40 + 0.072 * 40
    assert out[0] == out[1] == out[2] and abs(out[0] - luma) <= 1


def test_the_default_or_empty_adjust_is_the_identity():
    image = Image.new("RGBA", (3, 3), RED)
    assert rendering_adjust.adjust_image(image, None) is image and rendering_adjust.adjust_image(image, {}) is image
    assert rendering_adjust.adjust_image(image, {"brightness_pct": 100, "saturation_pct": 100}).getpixel((1, 1)) == RED


def test_blur_sigma_is_millimetres_times_dpi_over_25_4():
    dot = Image.new("RGBA", (41, 41), (0, 0, 0, 255))
    dot.putpixel((20, 20), (255, 255, 255, 255))
    out = rendering_adjust.adjust_image(dot, {"blur_mm": 2}, dpi=25.4)         # sigma = 2 px
    peak = out.getpixel((20, 20))[0]
    assert abs(peak - 255 / (2 * 3.14159265 * 4)) <= 3                          # the Gaussian's peak, 1 / (2 pi sigma^2)
    wide = rendering_adjust.adjust_image(dot, {"blur_mm": 2}, dpi=50.8).getpixel((20, 20))[0]   # sigma = 4 px
    assert wide < peak


def test_blur_works_on_premultiplied_alpha_so_edges_fade_without_darkening():
    square = Image.new("RGBA", (30, 30), (0, 0, 0, 0))
    square.paste((220, 30, 30, 255), (8, 8, 22, 22))
    out = rendering_adjust.adjust_image(square, {"blur_mm": 1}, dpi=25.4 * 3)
    r, g, b, a = out.getpixel((7, 15))
    assert 0 < a < 255 and r > 180 and g < 60            # a translucent red edge, not a grey-black one
    assert out.getpixel((0, 0))[3] == 0                   # far away stays transparent


# --- on the page, front and back ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("face", FACES)
def test_saturation_zero_greys_an_image_layer(face):
    asset = uid()
    out = render([pic(asset, adjust={"saturation_pct": 0})], face, {asset: swatch()})
    r, g, b = pixel(out, 25, 25)
    assert abs(r - g) <= 2 and abs(g - b) <= 2
    plain = render([pic(asset)], face, {asset: swatch()})
    assert pixel(plain, 25, 25)[0] - pixel(plain, 25, 25)[1] > 100


@pytest.mark.parametrize("face", FACES)
def test_brightness_and_contrast_change_the_printed_pixels(face):
    asset = uid()
    bright = pixel(render([pic(asset, adjust={"brightness_pct": 150})], face, {asset: swatch()}), 25, 25)
    assert all(abs(a - b) <= 3 for a, b in zip(bright, reference(RED[:3], 150)))
    flat = pixel(render([pic(asset, adjust={"contrast_pct": 0})], face, {asset: swatch()}), 25, 25)
    assert all(abs(value - 128) <= 3 for value in flat)


@pytest.mark.parametrize("face", FACES)
def test_adjust_applies_to_a_photo_layer(face):
    photo = layer("photo", 10, 10, 30, 40, shape="square", adjust={"saturation_pct": 0})
    out = render_png(doc_of([photo], face), RenderContext(photo=swatch(size=(60, 80)), values={"name": "A B"}), side=face)
    r, g, b = pixel(out, 25, 30)
    assert abs(r - g) <= 2 and abs(g - b) <= 2


@pytest.mark.parametrize("face", FACES)
def test_blur_softens_the_edge_of_an_image_layer(face):
    asset = uid()
    sharp = render([pic(asset)], face, {asset: swatch()})
    soft = render([pic(asset, adjust={"blur_mm": 1.5})], face, {asset: swatch()})
    assert pixel(sharp, 10.2, 25) != pixel(soft, 10.2, 25)       # the edge pixel is half-faded in the blurred one
    assert pixel(soft, 25, 25) == pytest.approx(pixel(sharp, 25, 25), abs=3)  # the middle is untouched


@pytest.mark.parametrize("face", FACES)
def test_a_grey_filter_now_works_on_an_image_layer(face):
    asset = uid()
    out = render([pic(asset, filter="grey")], face, {asset: swatch((200, 40, 40, 255))})
    r, g, b = pixel(out, 25, 25)
    assert abs(r - g) <= 2 and abs(g - b) <= 2


@pytest.mark.parametrize("face", FACES)
def test_rounded_corners_and_a_shadow_still_work_with_adjust(face):
    asset = uid()
    row = pic(asset, mask="rounded", radius_mm=8, adjust={"brightness_pct": 120},
              shadow={"dx_mm": 2, "dy_mm": 2, "blur_mm": 0, "colour": "#000000", "opacity_pct": 100})
    out = render([row], face, {asset: swatch()})
    assert pixel(out, 10.3, 10.3) == (255, 255, 255)             # the corner is cut by the mask
    assert pixel(out, 41, 25)[0] < 60                            # the hard shadow peeks out on the right edge


def test_the_effects_raster_is_chosen_for_adjust_and_for_an_image_filter_only():
    assert rendering_media.needs_raster({"kind": "image", "adjust": {"blur_mm": 1}})
    assert rendering_media.needs_raster({"kind": "image", "filter": "grey"})
    assert not rendering_media.needs_raster({"kind": "photo", "filter": "grey"})  # a photo keeps its direct filter path
    assert not rendering_media.needs_raster({"kind": "image"})


def test_a_background_image_takes_adjust():
    data = swatch((200, 40, 40, 255))
    page = rendering_media.blurred_background(data, {"fit": "cover", "adjust": {"saturation_pct": 0}}, 54, 86)
    r, g, b, _a = page.getpixel((page.width // 2, page.height // 2))
    assert abs(r - g) <= 2 and abs(g - b) <= 2
    plain = rendering_media.blurred_background(data, {"fit": "cover"}, 54, 86)
    assert plain.getpixel((10, 10))[0] - plain.getpixel((10, 10))[1] > 100


# --- PDF and PNG are the same page -------------------------------------------------------------------------------------

@pytest.mark.parametrize("face", FACES)
def test_the_png_is_the_pdf_page_rasterised(face):
    from apps.card_designs.raster import pdf_page_to_png
    from apps.card_designs.rendering import render_pdf
    asset = uid()
    doc = doc_of([pic(asset, adjust={"brightness_pct": 130, "saturation_pct": 40, "blur_mm": 0.4}, mask="rounded")], face)
    context = RenderContext(assets={asset: swatch()}, values={"name": "A B"})
    assert pdf_page_to_png(render_pdf(doc, context, sides=(face,)), 0) == render_png(doc, context, side=face)

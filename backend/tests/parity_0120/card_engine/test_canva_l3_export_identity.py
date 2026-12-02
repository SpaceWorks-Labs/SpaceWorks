"""Lane L3 export identity: a kitchen-sink card (curved text, hollow letters, case, an adjusted image and photo) on BOTH
faces is the same page in the print PDF and in the PNG, and bleed leaves the trim region untouched (plan section 2.6)."""
from io import BytesIO

import pytest
from PIL import Image, ImageChops

from apps.card_designs.layout import normalize_document
from apps.card_designs.print_export import render_print_pdf, render_print_png
from apps.card_designs.raster import pdf_page_to_png
from apps.card_designs.rendering import RenderContext, render_png

from .conftest import document, layer, png, uid

FACES = ("front", "back")


def kitchen_sink(face, asset):
    layers = [
        layer("text", 3, 6, 48, 20, text="spacE woRKs", font_family="Outfit", font_weight=700, font_size_pt=18,
              colour="#142C2A", text_case="title", curve_deg=80),
        layer("text", 3, 28, 48, 14, text="HM", font_family="Outfit", font_weight=700, font_size_pt=40, colour="#006E63",
              hollow=True),
        layer("data_field", 3, 44, 48, 8, field="name", text="{{name}}", font_family="Outfit", font_weight=400,
              font_size_pt=11, colour="#142C2A", text_case="upper"),
        layer("image", 6, 54, 20, 20, asset_id=asset, fit="cover", mask="rounded", radius_mm=3,
              adjust={"brightness_pct": 120, "contrast_pct": 110, "saturation_pct": 60, "blur_mm": 0.2}),
        layer("photo", 30, 54, 18, 24, shape="rounded", adjust={"saturation_pct": 0}),
    ]
    base = document([] if face == "back" else layers)
    if face == "back":
        base = {**base, "back_enabled": True, "back": {"layers": layers}}
    return normalize_document(base, check_contrast=False)


def context(asset):
    return RenderContext(assets={asset: png((40, 40), (200, 40, 40, 255))}, photo=png((60, 80), (30, 120, 200, 255)),
                         values={"name": "Fathima Shenza"})


@pytest.mark.parametrize("face", FACES)
def test_the_print_pdf_page_and_the_png_are_pixel_identical(face):
    asset = uid()
    doc, ctx = kitchen_sink(face, asset), context(asset)
    pdf = render_print_pdf(doc, ctx, sides=(face,), bleed_mm=0, crop_marks=False)
    assert pdf_page_to_png(pdf, 0, dpi=150) == render_png(doc, ctx, side=face, dpi=150)
    assert render_print_png(doc, ctx, side=face, bleed_mm=0, dpi=150) == pdf_page_to_png(pdf, 0, dpi=150)


@pytest.mark.parametrize("face", FACES)
def test_bleed_keeps_the_trim_region_the_same(face):
    asset = uid()
    doc, ctx = kitchen_sink(face, asset), context(asset)
    plain = Image.open(BytesIO(render_print_png(doc, ctx, side=face, bleed_mm=0, dpi=100))).convert("RGB")
    bled = Image.open(BytesIO(render_print_png(doc, ctx, side=face, bleed_mm=2.54, dpi=100))).convert("RGB")
    inset = 10  # 2.54 mm at 100 dpi
    trim = bled.crop((inset, inset, inset + plain.width, inset + plain.height))
    diff = ImageChops.difference(plain, trim).convert("L")
    assert sum(diff.getdata()) / (plain.width * plain.height) < 2.0

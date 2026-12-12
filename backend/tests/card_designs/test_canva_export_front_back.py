"""Card Studio (lane L1, "Front AND back" export check): a two-sided design's print PDF is the front page then the back page, each
with its own bleed and crop marks and page boxes (duplex-ready, same size and orientation), and the PNG is one face at a time."""
from io import BytesIO

import pytest
from PIL import Image
from pypdf import PdfReader

from apps.card_designs.layout import normalize_document
from apps.card_designs.print_export import render_print_pdf, render_print_png
from apps.card_designs.rendering import RenderContext

from tests.parity_0120.card_engine.conftest import document, layer

pytestmark = pytest.mark.django_db
PT = 72 / 25.4


def _two_sided():
    front = [layer("band", 0, 0, 53.98, 12, fill="#006E63"), layer("text", 4, 20, 46, 8, text="FRONT", font_size_pt=14, colour="#142C2A")]
    back = [layer("band", 0, 73.6, 53.98, 12, fill="#142C2A"), layer("text", 4, 20, 46, 8, text="BACK", font_size_pt=14, colour="#142C2A")]
    base = document(front)
    return normalize_document({**base, "back_enabled": True, "back": {"layers": back,
                                                                      "background": {"kind": "colour", "colour": "#DFFF8F"}}},
                              check_contrast=False)


def _pages(pdf):
    return PdfReader(BytesIO(pdf)).pages


def test_a_two_sided_print_pdf_is_front_then_back_with_boxes_and_the_same_page_size():
    pdf = render_print_pdf(_two_sided(), RenderContext(), bleed_mm=3, crop_marks=True)
    pages = _pages(pdf)
    assert len(pages) == 2
    sizes = {(round(float(page.mediabox.width), 2), round(float(page.mediabox.height), 2)) for page in pages}
    assert len(sizes) == 1                                   # one page size: a duplex print lines the faces up
    for page in pages:
        assert page.trimbox is not None and page.bleedbox is not None
        assert float(page.trimbox.width) == pytest.approx(53.98 * PT, abs=0.1)
        assert float(page.bleedbox.width) == pytest.approx((53.98 + 6) * PT, abs=0.1)
    texts = [page.extract_text() for page in pages]
    assert "FRONT" in texts[0] and "BACK" not in texts[0]
    assert "BACK" in texts[1] and "FRONT" not in texts[1]


def test_crop_marks_are_drawn_on_each_page():
    two = _pages(render_print_pdf(_two_sided(), RenderContext(), bleed_mm=3, crop_marks=True))
    plain = _pages(render_print_pdf(_two_sided(), RenderContext(), bleed_mm=3, crop_marks=False))
    for marked, bare in zip(two, plain):
        assert len(marked.get_contents().get_data()) > len(bare.get_contents().get_data())
        assert float(marked.mediabox.width) == pytest.approx(float(bare.mediabox.width) + 2 * 7 * PT, abs=0.1)


def test_a_one_sided_design_is_one_page():
    one = normalize_document(document([layer("band", 0, 0, 53.98, 12, fill="#006E63")]), check_contrast=False)
    assert len(_pages(render_print_pdf(one, RenderContext(), bleed_mm=3, crop_marks=True))) == 1


def test_the_png_is_one_face_at_a_time_with_the_bleed_and_the_faces_differ():
    doc = _two_sided()
    front = Image.open(BytesIO(render_print_png(doc, RenderContext(), side="front", bleed_mm=3))).convert("RGB")
    back = Image.open(BytesIO(render_print_png(doc, RenderContext(), side="back", bleed_mm=3))).convert("RGB")
    assert front.size == back.size == (round((53.98 + 6) / 25.4 * 300), round((85.6 + 6) / 25.4 * 300))
    assert front.getpixel((front.width // 2, 5)) != back.getpixel((back.width // 2, 5)) or front.tobytes() != back.tobytes()
    assert front.tobytes() != back.tobytes()

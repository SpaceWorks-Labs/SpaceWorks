"""REVIEW-CARD-STUDIO: proofs for document-validation findings (cumulative pattern budget, trailing-newline colours, alt text controls).

Each test is written to FAIL on the code as reviewed and to pass once the finding is fixed.
"""
import pytest
from rest_framework.exceptions import ValidationError

from apps.card_designs import layout_canva, rendering_pattern
from apps.card_designs.layout import normalize_document

from tests.parity_0120.card_engine.conftest import document, layer, uid  # noqa: F401


def _shape(**extra):
    return layer("shape", 0, 0, 53.9, 85.5, **{"shape": "rect", "fill": "#E7F3F1", **extra})


def _norm(doc):
    return normalize_document(doc, check_contrast=False)


# --- RC-1: the pattern budget is per layer, not per document ----------------------------------------------------------
def test_rc1_a_document_cannot_stack_unbounded_pattern_work_across_layers_and_faces():
    """60 card-sized dot patterns per face x 2 faces. Each layer passes the 6000-primitive estimate on its own; together the
    renderer is asked for ~250k circles, and a print PDF with bleed draws every side NINE times (`print_export._mirrored`)."""
    pattern = {"kind": "dots", "colour": "#006E63", "scale_mm": 1.5}
    front = [_shape(pattern=pattern) for _ in range(60)]
    back = [_shape(pattern=pattern) for _ in range(60)]
    doc = {**document(front), "back_enabled": True, "back": {"layers": back}}
    try:
        clean = _norm(doc)
    except ValidationError:
        return  # refused at save: the finding is fixed
    total = 0
    for face in ("front", "back"):
        for item in clean[face]["layers"]:
            if item.get("pattern"):
                total += len(rendering_pattern.primitives(item["pattern"], item["w_mm"], item["h_mm"]))
    assert total <= 4 * layout_canva.MAX_PATTERN_PRIMITIVES, f"document accepted with {total} pattern primitives"


# --- RC-2: HEX uses `$` so a colour with a trailing newline is accepted and stored ------------------------------------
@pytest.mark.parametrize("where", ["shape_fill", "pattern_colour", "text_colour", "background"])
def test_rc2_a_colour_with_a_trailing_newline_is_refused(where):
    bad = "#ABCDEF\n"
    if where == "shape_fill":
        doc = document([_shape(fill=bad)])
    elif where == "pattern_colour":
        doc = document([_shape(pattern={"kind": "dots", "colour": bad, "scale_mm": 4})])
    elif where == "text_colour":
        doc = document([layer("text", 3, 3, 40, 10, text="Hi", colour=bad)])
    else:
        doc = document([], background={"kind": "colour", "colour": bad})
    try:
        clean = _norm(doc)
    except ValidationError:
        return
    stored = repr(clean)
    assert "\\n" not in stored, f"a newline-terminated colour was stored: {where}"


# --- RC-3: alt text accepts bidi overrides, DEL and C1 controls ---------------------------------------------------------
@pytest.mark.parametrize("alt", ["‮evil", "a\u0085b", "x\x7fy", "a b"])
def test_rc3_alt_text_is_plain_text_without_control_or_bidi_characters(alt):
    row = layer("image", 3, 3, 20, 20, asset_id=uid(), alt=alt)
    try:
        clean = _norm(document([row]))
    except ValidationError:
        return
    assert "alt" not in clean["front"]["layers"][0], f"alt text with {alt!r} was stored"

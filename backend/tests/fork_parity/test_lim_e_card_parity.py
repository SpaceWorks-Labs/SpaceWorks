import hashlib
import json
from io import BytesIO
from unittest.mock import Mock

import pytest
from fontTools.ttLib import TTFont
from reportlab.lib.units import mm

from apps.audit.models import AuditLog
from apps.card_designs import font_store, rendering_background, rendering_text
from apps.events.models import EventCertificateTemplateRevision
from apps.operations import printable_fonts
from scripts.bundle_cjk_fonts import canvas_subsets
from tests.events.checkin_helpers import client_for, make_event
from tests.events.staff_grant_helpers import grant_fixture
from tests.events.ticketing_helpers import event_space


@pytest.mark.parametrize("bold,label", [(False, "regular"), (True, "bold")])
def test_bundled_canvas_subsets_match_print_face_and_glyph_coverage(bold, label):
    manifest = json.loads((font_store.CANVAS_FONT_ROOT / "coverage.json").read_bytes())[label]
    groups = list(canvas_subsets(bold))
    assert len(manifest) == len(groups)
    for glyph in "京かな한𠮷":
        (index, filename), = [(index, filename) for index, (filename, codes) in enumerate(groups) if ord(glyph) in codes]
        assert filename == printable_fonts.select_font(glyph, "sans", bold)
        item = manifest[index]
        expected = {code for first, last in item["ranges"] for code in range(first, last + 1)}
        data = (font_store.CANVAS_FONT_ROOT / f"{item['id']}.ttf").read_bytes()
        assert item["id"] == f"{label}-{index}-{hashlib.sha256(data).hexdigest()[:12]}"
        with TTFont(BytesIO(data)) as font:
            assert set(font.getBestCmap()) >= expected
            assert ord(glyph) in expected


def test_cjk_watermark_centres_real_font_runs_on_the_pdf_baseline(monkeypatch):
    canvas = Mock()
    text = "東京 𠮷"
    draw = Mock()
    monkeypatch.setattr(rendering_text, "draw_runs", draw)
    rendering_background.draw_watermark(canvas, {"watermark": {"kind": "text", "text": text, "angle_deg": 42,
                                                               "colour": "#006E63", "opacity_pct": 17}},
                                        {"page_width_mm": 210, "page_height_mm": 297}, None)
    _, runs, start, baseline, size = draw.call_args.args
    assert "".join(part for _, part in runs) == text
    assert any(font.startswith("Print-NotoSans") for font, _ in runs)
    assert size / mm == pytest.approx(84)
    assert baseline / mm == pytest.approx(-28)
    assert start == pytest.approx(-sum(rendering_text.string_width(part, font, size) for font, part in runs) / 2)
    canvas.translate.assert_called_once_with(105 * mm, 148.5 * mm)
    canvas.rotate.assert_called_once_with(-42)
    canvas.setFillAlpha.assert_called_once_with(0.17)


@pytest.mark.django_db
def test_certificate_draft_fonts_require_live_editor_authority_and_store_no_revision():
    space, _manager, editor, event, _grant = grant_fixture()
    space.enabled_features += ["events.certificate_designer"]
    space.save(update_fields=["enabled_features"])
    url = f"/api/v1/admin/events/{event.pk}/certificate-template/"
    query = {"font": "canvas-fallback", "weight": 0}
    api = client_for(editor)
    audit_count = AuditLog.objects.filter(makerspace=space).count()

    manifest = api.get(url, query)
    assert (manifest.status_code, manifest["Content-Type"]) == (200, "application/json")
    assert set(manifest.json()) == {"regular", "bold"}
    wanted = next(item for item in manifest.json()["bold"] if any(a <= ord("京") <= b for a, b in item["ranges"]))
    font = api.get(url, {**query, "subset": wanted["id"]})
    assert (font.status_code, font["Content-Type"], font.content[:4]) == (200, "font/ttf", b"\x00\x01\x00\x00")
    face = api.get(url, {"font": "noto-sans-jp", "weight": 700, "coverage": "true"})
    assert face.status_code == 200
    assert any(a <= ord("京") <= b for a, b in face.json()["ranges"])
    primary = api.get(url, {"font": "noto-sans-jp", "weight": 700})
    assert (primary.status_code, primary["Content-Type"], primary.content[:4]) == (200, "font/ttf", b"\x00\x01\x00\x00")

    invalid = api.get(url, {**query, "subset": "../coverage.json"})
    assert (invalid.status_code, invalid.json()["code"]) == (404, "not_found")
    foreign = make_event(event_space("foreign-certificate-font"))
    denied = api.get(f"/api/v1/admin/events/{foreign.pk}/certificate-template/", query)
    assert (denied.status_code, denied.json()["code"]) == (404, "not_found")
    assert not EventCertificateTemplateRevision.objects.filter(event=event).exists()
    assert AuditLog.objects.filter(makerspace=space).count() == audit_count

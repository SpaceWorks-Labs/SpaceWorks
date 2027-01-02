"""A printed paper carries the day where the event happens, not the UTC day."""
import uuid
from datetime import datetime, timezone as dt_timezone
from types import SimpleNamespace

# 20:00 on 15 January in New York is already 16 January in UTC.
EVENING = datetime(2027, 1, 16, 1, 0, tzinfo=dt_timezone.utc)


def _certificate(**more):
    return SimpleNamespace(serial=uuid.uuid4(), revision=1, recipient_name="Asha", event_title="Meetup", issuer_name="Lab",
                           event_starts_at=EVENING, event_timezone_name="America/New_York", **more)


def test_the_certificate_without_a_saved_layout_prints_the_events_day(monkeypatch):
    from reportlab.pdfgen.canvas import Canvas

    from apps.events.certificate_rendering_legacy import render_legacy_certificate_pdf

    written = []
    monkeypatch.setattr(Canvas, "drawCentredString", lambda self, x, y, text: written.append(str(text)))
    render_legacy_certificate_pdf(_certificate())
    assert "15 January 2027" in written and "16 January 2027" not in written


def test_the_certificate_without_artwork_prints_the_events_day(monkeypatch):
    from apps.events import certificate_rendering

    written = []
    monkeypatch.setattr(certificate_rendering, "text_box",
                        lambda canvas, text, element, **kwargs: written.append(str(text)))
    snapshot = {"page_width_mm": 297, "page_height_mm": 210, "artwork_object_key": "", "name_box": {}}
    certificate_rendering._draw_text(None, _certificate(layout_snapshot=snapshot))
    assert "15 January 2027" in written and "16 January 2027" not in written

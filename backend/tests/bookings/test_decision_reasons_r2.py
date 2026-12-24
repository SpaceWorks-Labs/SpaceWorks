"""line-web-04b r2 F8 (decision 2273): a reason the app writes is translated for the reader; typed words stay as typed."""

from types import SimpleNamespace

from apps.bookings import decision_reasons, notifications


def _fake_gettext(message):
    return f"<fr>{message}"


def test_fixed_reason_is_translated_and_typed_reason_is_unchanged(monkeypatch):
    monkeypatch.setattr(decision_reasons, "gettext", _fake_gettext)
    assert decision_reasons.reason_text("The event was cancelled.") == "<fr>The event was cancelled."
    assert decision_reasons.reason_text("Roof leak, sorry") == "Roof leak, sorry"


def test_mail_reason_line_goes_through_translation(monkeypatch):
    monkeypatch.setattr(decision_reasons, "gettext", _fake_gettext)
    monkeypatch.setattr(notifications, "gettext", _fake_gettext)
    row = SimpleNamespace(decision_reason="The event was cancelled.")
    assert notifications._with_reason("Body", row, "cancelled") == "Body\n\n<fr>Reason: %(reason)s\n" % {"reason": "<fr>The event was cancelled."}
    typed = SimpleNamespace(decision_reason="Roof leak, sorry")
    assert notifications._with_reason("Body", typed, "rejected").endswith("Roof leak, sorry\n")

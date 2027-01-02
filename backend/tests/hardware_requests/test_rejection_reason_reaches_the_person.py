"""Decision 2266: a refusal always carries its reason, also when a space reworded the notice. No database."""
from types import SimpleNamespace as NS

import pytest

from apps.hardware_requests import notifications_p2_requests as notices
from apps.hardware_requests.member_history_serializers import OwnBorrowingHistorySerializer


def _message(monkeypatch, event="rejected", reason="Broken <until> March", text="We said no.", html=""):
    monkeypatch.setattr(notices, "hardware_context", lambda row, staff: {})
    monkeypatch.setattr(notices, "render", lambda *a, **k: {"subject": "S", "text_body": text, "html_body": html})
    return notices.requester_message(NS(makerspace=None, rejection_reason=reason), event)


def test_a_reworded_refusal_still_gives_the_reason(monkeypatch):
    message = _message(monkeypatch, html="<b>No.</b>")
    assert message["text_body"] == "We said no.\n\nReason: Broken <until> March"
    assert message["html_body"] == "<b>No.</b><p>Reason: Broken &lt;until&gt; March</p>"


def test_the_reason_is_not_said_twice(monkeypatch):
    text = "Rejected.\n\nReason: Broken <until> March"
    assert _message(monkeypatch, text=text)["text_body"] == text


@pytest.mark.parametrize("event", ["accepted", "issued", "returned"])
def test_an_old_reason_never_joins_another_notice(monkeypatch, event):
    assert _message(monkeypatch, event=event)["text_body"] == "We said no."


@pytest.mark.parametrize("status, shown", [("rejected", "No stock"), ("accepted", ""), ("pending_approval", "")])
def test_the_history_gives_the_reason_only_for_a_refusal(status, shown):
    row = NS(status=status, rejection_reason="No stock")
    assert OwnBorrowingHistorySerializer().get_rejection_reason(row) == shown

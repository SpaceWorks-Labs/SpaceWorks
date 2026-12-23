"""line-messages-02-r2: non-object Meta `context` (L4), browser-alert subscription cap (P3-F6).

The scheduled-notice skip test moved to tests/notifications/test_line_messages_02_r3.py, which now pins that
the space announces such notices (decision 2075)."""
from types import SimpleNamespace

import pytest

from apps.integrations import notification_wa_journal


@pytest.mark.parametrize("context", ["x", ["id"], 7, None, {"id": "wamid.1"}])
def test_meta_item_with_a_non_object_context_is_accepted(monkeypatch, context):
    seen = {}
    monkeypatch.setattr(notification_wa_journal, "verified_item_event", lambda *args: None)
    monkeypatch.setattr(notification_wa_journal, "destination_digest", lambda *args: "digest")
    monkeypatch.setattr(notification_wa_journal, "accept_callback",
                        lambda config, event, **kwargs: seen.update(kwargs) or "accepted")
    row = {"id": "wamid.status", "status": "sent", "recipient_id": "+14155550121", "context": context}
    assert notification_wa_journal.accept_meta_item(SimpleNamespace(), ("statuses", row)) == "accepted"
    expected = "wamid.1" if isinstance(context, dict) else ""
    assert seen["protection"]["context_id"] == expected


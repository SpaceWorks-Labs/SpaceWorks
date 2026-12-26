"""A receipt mail that has left keeps its audit row when the space closed while it was sent. No database."""
from contextlib import nullcontext
from types import SimpleNamespace as NS

import pytest

from apps.audit import services as audit
from apps.core import closing_receipt as module
from apps.shop import receipts
from apps.space_controls.errors import SpaceSuspended
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed


class Order:
    class Channel:
        POS = "pos"

    pk, makerspace_id, makerspace, buyer_id = 5, 7, NS(pk=7), None
    guest_email, channel = "buyer@example.test", "online"


@pytest.mark.parametrize("refusal, kept_by_space", [
    (None, True), (SpaceSuspended(), True), (SourceMigrationGateClosed("copying"), False)],
    ids=["open", "paused", "copying"])
def test_the_send_is_answered_and_recorded_whatever_happened_to_the_space(monkeypatch, refusal, kept_by_space):
    state, rows, space = NS(sent=False), [], NS(pk=7)
    order = Order()
    Order.objects = NS(select_for_update=lambda **_k: NS(get=lambda **_k: order))

    def lock(*_a, role, **_k):
        if role == "write" and state.sent and refusal:
            raise refusal
        return NS(get=lambda: space, first=lambda: space)

    def send(_key, _to, _send):
        state.sent = True
        return {"sent": True, "reason": ""}

    monkeypatch.setattr(receipts, "lock_makerspaces", lock)
    monkeypatch.setattr(module, "lock_makerspace_rows", lock)
    monkeypatch.setattr(receipts.transaction, "atomic", nullcontext)
    monkeypatch.setattr("apps.integrations.mail_outcome.send_once", send)
    monkeypatch.setattr(audit, "record", lambda actor, action, **kw: rows.append((action, kw)))

    assert receipts.email_receipt(order) == {"sent": True, "reason": ""}
    (action, kw), = rows
    assert (action, kw["makerspace"], kw["target"]) == (
        "shop.receipt_emailed", space if kept_by_space else None, order)
    assert kw["meta"] == {"guest_email_saved": False, "sent": True, "reason": ""}

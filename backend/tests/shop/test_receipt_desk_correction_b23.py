"""A confirmed correction replaces the till's mistyped address (backend-B23 r5 F3). No database."""

from unittest.mock import create_autospec
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from django.core.cache import cache

from apps.audit.services import _sanitize_meta
from apps.shop import receipts
from apps.shop.models import ShopOrder


class Order(SimpleNamespace):
    Channel = ShopOrder.Channel

    def save(self, update_fields):
        self.saves.append(list(update_fields))


@pytest.mark.parametrize("channel,kept", [("pos", "asha@example.test"), ("online", "asha@exmaple.test")])
def test_only_a_desk_sale_takes_the_corrected_address(monkeypatch, channel, kept):
    cache.clear()
    order = Order(pk=1, makerspace_id=7, makerspace=None, buyer_id=None, channel=channel,
                  guest_email="asha@exmaple.test", saves=[])
    Order.objects = SimpleNamespace(select_for_update=lambda of: SimpleNamespace(get=lambda **kwargs: order))
    mailed, audited = [], []
    monkeypatch.setattr(receipts.transaction, "atomic", nullcontext)
    monkeypatch.setattr(receipts, "lock_makerspaces", create_autospec(receipts.lock_makerspaces, return_value=None))
    monkeypatch.setattr(receipts, "closing_receipt", lambda pk: nullcontext(SimpleNamespace(space=None)))
    monkeypatch.setattr("apps.shop.receipt_mail.send_receipt",
                        lambda row, to: mailed.append(to) or {"sent": True, "reason": ""})
    monkeypatch.setattr("apps.audit.services.record", lambda *a, **k: audited.append(k["meta"]))
    receipts.email_receipt(order, "asha@example.test", confirm_other=True)
    cache.clear()
    receipts.email_receipt(order)
    assert mailed == ["asha@example.test", kept] and order.guest_email == kept
    assert audited[0].get("address_replaced") == (True if channel == "pos" else None)
    assert [_sanitize_meta(meta) for meta in audited] == audited  # the real cleaning step changes nothing
    assert "@" not in str(audited)

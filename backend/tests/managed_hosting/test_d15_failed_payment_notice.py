"""d15 F3: a delayed payment of a hosting invoice that failed is told to the space's billing contacts, once."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from apps.managed_hosting import billing_notices, online_release


@pytest.mark.parametrize(("failed", "cleared", "told"), [(True, 1, 1), (False, 1, 0), (True, 0, 0)])
def test_only_a_failed_payment_that_released_its_page_is_told(monkeypatch, failed, cleared, told):
    invoice = SimpleNamespace(pk=5, makerspace=None)
    rows = MagicMock()
    rows.update.return_value = cleared  # a redelivery matches no row
    monkeypatch.setattr(online_release.HostingInvoice, "objects", MagicMock(**{"filter.return_value": rows}))
    monkeypatch.setattr(online_release, "lock_audited_rows", lambda *_, **__: MagicMock(**{"first.return_value": invoice}))
    monkeypatch.setattr(online_release.transaction, "atomic", nullcontext)
    monkeypatch.setattr(online_release.transaction, "on_commit", lambda call, robust: call())
    monkeypatch.setattr(online_release.audit, "record", Mock())
    notify = Mock()
    monkeypatch.setattr(online_release, "notify", notify)

    online_release.release_failed_checkout(5, "cs_1", failed=failed)

    assert notify.call_count == told
    if told:
        notify.assert_called_once_with(invoice, "payment_failed", slot="cs_1")


def test_the_notice_says_the_invoice_is_still_unpaid(monkeypatch):
    found = MagicMock()
    found.filter.return_value.values_list.return_value.first.return_value = "H-7"
    monkeypatch.setattr(billing_notices.HostingInvoice, "objects", found)
    envelope = SimpleNamespace(event="hosting_invoice_payment_failed", source_id="5",
                               makerspace=SimpleNamespace(slug="space"))

    text = billing_notices.render(envelope)["text"]

    assert "H-7" in text and "did not go through" in text and "still unpaid" in text
    assert "payment_failed" in billing_notices.KINDS

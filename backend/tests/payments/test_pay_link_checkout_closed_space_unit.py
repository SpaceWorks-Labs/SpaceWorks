"""A space that closes while a pay-link checkout runs is refused as closed, not as "payment unavailable"."""

from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from rest_framework.test import APIRequestFactory

from apps.payments_rail import views_pay_link_checkout as view
from apps.space_controls.errors import SpaceReadOnly
from apps.tenant_migration import gate_runtime
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed


@pytest.mark.parametrize("refusal", [SpaceReadOnly(), SourceMigrationGateClosed("frozen")])
def test_the_closed_space_refusal_reaches_the_gate_handler(monkeypatch, refusal):
    payment = SimpleNamespace(pk=1, makerspace_id=1, status="pending")

    def refuse(*_args, **_kwargs):
        raise refusal

    monkeypatch.setattr(view, "live_link", lambda _token: SimpleNamespace(payment=payment, created_by=None))
    for name in ("require_payable_subject", "settlement_in_progress", "live_checkout_url"):
        monkeypatch.setattr(view, name, lambda _payment: None)
    monkeypatch.setattr(view, "online_payments_enabled_for", lambda _payment: True)
    monkeypatch.setattr(view, "create_checkout_url", refuse)
    monkeypatch.setattr(view.PublicPayLinkCheckoutView, "throttle_classes", [])
    monkeypatch.setattr(gate_runtime, "tenant_write", lambda _id: nullcontext())

    with pytest.raises(type(refusal)):
        view.PublicPayLinkCheckoutView.as_view()(APIRequestFactory().post("/"), token="tok")

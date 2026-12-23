"""backend-B25 S1: the native rail may settle an archived space's debt, as the web checkout may."""
from types import SimpleNamespace
from unittest.mock import Mock

from apps.payments_rail import views_member_mobile as views
from apps.space_controls.write_policy import archived_settlement_permitted


def test_the_native_intent_is_created_with_the_archived_settlement_permit(monkeypatch):
    payment = SimpleNamespace(pk=1, makerspace=object())
    rows = SimpleNamespace(filter=lambda **_: SimpleNamespace(first=lambda: payment))
    seen = []
    for name in ("require_native_charge_selection", "require_module", "require_payable_subject"):
        monkeypatch.setattr(views, name, Mock())
    monkeypatch.setattr(views, "member_payment_queryset", lambda *_: rows)
    monkeypatch.setattr(views, "online_payments_enabled_for", lambda _: True)
    monkeypatch.setattr(views, "create_mobile_intent",
                        lambda *_, **__: seen.append(archived_settlement_permitted()) or {})
    views.MemberMobilePaymentIntentView().post(SimpleNamespace(user=object()), 1, 1)
    assert seen == [True]
    assert not archived_settlement_permitted()

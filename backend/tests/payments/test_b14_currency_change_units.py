"""backend-B14 F8: an unconfirmed currency change is refused while prices are stored. No database."""

from types import SimpleNamespace

import pytest
from django.apps import apps

from apps.payments import currency_change

SPACE = SimpleNamespace(pk=7)


def test_every_price_source_names_real_fields():
    for _kind, label, lookup, query in currency_change.SOURCES:
        str(apps.get_model(label)._default_manager.filter(query, **{lookup: SPACE.pk}).query)


def test_unconfirmed_change_is_a_typed_409_listing_what_is_affected(monkeypatch):
    affected = [{"kind": "events", "count": 2}]
    monkeypatch.setattr(currency_change, "stored_prices", lambda _pk: affected)
    with pytest.raises(currency_change.CurrencyChangeNeedsConfirmation) as refusal:
        currency_change.confirm_currency_change(None, SPACE, "inr", "usd", False)
    assert refusal.value.status_code == 409
    assert refusal.value.detail["code"] == "currency_change_confirmation_required"
    assert [str(row["kind"]) for row in refusal.value.detail["affected"]] == ["events"]


@pytest.mark.parametrize("prices,after,confirmed,audited", [
    ([{"kind": "events", "count": 2}], "usd", True, 1),
    ([], "usd", False, 0),
    ([{"kind": "events", "count": 2}], "inr", False, 0),
])
def test_only_a_confirmed_repricing_is_audited(monkeypatch, prices, after, confirmed, audited):
    calls = []
    monkeypatch.setattr(currency_change, "stored_prices", lambda _pk: prices)
    monkeypatch.setattr(currency_change.audit, "record", lambda *args, **kwargs: calls.append((args, kwargs)))
    currency_change.confirm_currency_change("actor", SPACE, "inr", after, confirmed)
    assert len(calls) == audited
    if audited:
        assert calls[0][1]["meta"] == {"currency_from": "inr", "currency_to": "usd", "affected_count": 2}

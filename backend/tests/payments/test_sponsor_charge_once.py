"""money-once: what a sponsor agreed to pay is raised once per Idempotency-Key (no database)."""

from decimal import Decimal
from types import SimpleNamespace

from apps.payments.donations import sponsors
from apps.payments.donations.models import Sponsor, SponsorshipCharge
from apps.payments.models import Payment
from tests.once_helpers import ACTOR, Log, Rows, books_once


def test_a_repeated_charge_is_raised_once(monkeypatch):
    sponsor = Sponsor(pk=7, makerspace_id=1, name="Acme")
    rows, payments = Rows(SponsorshipCharge), Rows(Payment)
    monkeypatch.setattr(sponsors, "require_fundraising_locked", lambda *args, **kwargs: SimpleNamespace(pk=1))
    monkeypatch.setattr(sponsors, "Sponsor", SimpleNamespace(objects=SimpleNamespace(
        select_for_update=lambda: SimpleNamespace(get=lambda **_wanted: sponsor))))
    monkeypatch.setattr(sponsors, "SponsorshipCharge", SimpleNamespace(objects=rows))
    monkeypatch.setattr("apps.payments.models.Payment", SimpleNamespace(SubjectType=Payment.SubjectType, objects=payments))
    monkeypatch.setattr("apps.payments.services.create_payment", lambda **_values: payments.create())
    monkeypatch.setattr("apps.payments.donations.services.space_currency", lambda _space: "usd")
    monkeypatch.setattr(sponsors, "audit", Log(monkeypatch))

    def send(key, actor, amount="500"):
        charge, _payment = sponsors.raise_charge.__wrapped__(sponsor, actor=actor, amount=Decimal(amount), idempotency_key=key)
        return charge
    books_once(send, lambda: len(payments.made), lambda key: send(key, ACTOR, "501"))
    # A sponsor archived meanwhile still gets the first answer; nothing new is raised.
    sponsor.archived_at = "2026-12-21"
    assert send("k1", ACTOR).repeat_of

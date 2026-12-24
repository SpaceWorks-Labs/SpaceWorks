"""A page left open never puts an old price back (screens-02b-r3 F1)."""
from decimal import Decimal

import pytest

from apps.machines.models import MakerspaceMachineTypePricing
from apps.payments.models import PricingDefaultLine
from apps.payments.pricing import card_payload as cards
from apps.payments.pricing.errors import PriceListStale


def payload(**over):
    line = {"component": "hourly", "amount": Decimal("2.00"), "cap": None, "grace_units": 0, "billing_increment": 0, "minimum": 0}
    return {"currency": "usd", "mode": "paid", "failed_job_charge": None, "lines": [{**line, **over}],
            "lending": {"deposit_amount": Decimal("0"), "deposit_blocks_issue": False}}


def test_the_version_follows_the_values_and_not_their_spelling():
    first = cards.card_version(payload())
    assert first == cards.card_version(payload(amount=Decimal("2.000")))
    others = [cards.card_version(payload(**over)) for over in ({"amount": Decimal("2.01")}, {"cap": Decimal("9")}, {"minimum": 5})]
    others += [cards.card_version({**payload(), **over}) for over in (
        {"mode": "free"}, {"currency": "eur"}, {"lending": {"deposit_amount": Decimal("1"), "deposit_blocks_issue": False}})]
    assert len({first, *others}) == 7


def test_only_a_sent_version_is_compared(monkeypatch):
    monkeypatch.setattr(cards, "card_payload", lambda card, actor: {"version": "now"})
    cards.require_card_version(None, None, None)
    cards.require_card_version(None, None, "now")
    with pytest.raises(PriceListStale) as refused:
        cards.require_card_version(None, None, "old")
    assert (refused.value.status_code, refused.value.detail["code"]) == (409, "stale_version")


@pytest.mark.django_db
def test_a_rate_card_saved_from_an_old_page_is_refused_and_nothing_changes():
    from tests.fixed_roles.helpers import staff_account
    from tests.payments.pricing.helpers import client, pricing_space
    space, _ = pricing_space("stale-card")
    api = client(staff_account(space, "stale-card-sm", "space_manager"))
    url = f"/api/v1/admin/makerspace/{space.pk}/pricing/loans"
    page = api.get(url).json()["version"]
    body = lambda amount, version: {"mode": "paid", "lines": [{"component": "rental_per_day", "amount": amount}], "expected_version": version}  # noqa: E731
    colleague = api.put(url, body("2.00", page), format="json")
    assert colleague.status_code == 200, colleague.data
    assert colleague.json()["version"] == api.get(url).json()["version"] != page
    for refused in (api.put(url, body("9.00", page), format="json"), api.post(f"{url}/impact", body("9.00", page), format="json")):
        assert refused.status_code == 409 and refused.json()["code"] == "stale_version"
    assert PricingDefaultLine.objects.get(default__makerspace=space, component="rental_per_day").amount == Decimal("2.00")
    assert api.put(url, body("9.00", colleague.json()["version"]), format="json").status_code == 200


@pytest.mark.django_db
def test_a_machine_type_price_saved_from_an_old_page_is_refused_and_nothing_changes():
    from apps.machines.models import MachineType
    from tests.fixed_roles.helpers import staff_account
    from tests.payments.pricing.helpers import client, pricing_space
    space, _ = pricing_space("stale-type")
    space.enabled_modules = sorted({*(space.enabled_modules or []), "machines"})
    space.save(update_fields=["enabled_modules"])
    kind = MachineType.objects.create(makerspace=space, slug="stale-type", name="Stale")
    api = client(staff_account(space, "stale-type-sm", "space_manager"))
    url = f"/api/v1/admin/makerspace/{space.pk}/machine-type-pricing"
    body = lambda rate, seen: {"rate_per_unit": rate, "flat_fee": "0", "payment_enabled": True, "expected_updated_at": seen}  # noqa: E731
    listed = next(row for row in api.get(url).json()["results"] if row["machine_type_id"] == kind.pk)
    assert listed["updated_at"] is None
    colleague = api.put(f"{url}/{kind.pk}", body("2.00", None), format="json")
    assert colleague.status_code == 200, colleague.data
    refused = api.put(f"{url}/{kind.pk}", body("9.00", None), format="json")
    assert refused.status_code == 409 and refused.json()["code"] == "stale_version"
    assert MakerspaceMachineTypePricing.objects.get(makerspace=space, machine_type=kind).rate_per_unit == Decimal("2.00")
    assert api.put(f"{url}/{kind.pk}", body("9.00", colleague.json()["updated_at"]), format="json").status_code == 200

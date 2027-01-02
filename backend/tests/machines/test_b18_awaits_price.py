"""backend-B18 r2 F12: a device never settles a job while a priced material report is unconfirmed."""
from types import SimpleNamespace

import pytest

from apps.machines import consumable_usage, job_policy


@pytest.mark.parametrize("prepay,tracked,price,held", [
    (False, True, 5, True), (True, True, 5, False), (False, False, 5, False), (False, True, 0, False)])
def test_only_a_priced_claim_on_a_pay_at_completion_job_waits_for_staff(monkeypatch, prepay, tracked, price, held):
    claim = SimpleNamespace(definition=SimpleNamespace(is_active=True, unit_price=price))
    monkeypatch.setattr(consumable_usage, "pending_claims", lambda _: [claim])
    monkeypatch.setattr(job_policy, "charges_tracked", lambda _: tracked)
    assert consumable_usage.awaits_staff_price(SimpleNamespace(prepay=prepay, makerspace=None)) is held

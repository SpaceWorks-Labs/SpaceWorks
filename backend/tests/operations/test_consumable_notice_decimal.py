from decimal import Decimal

import pytest

from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.notification_sources import source_eligible
from apps.machines.models import MachineConsumablePool
from tests.comp1.world import world


@pytest.mark.django_db
def test_string_decimal_pool_save_raises_notice_only_when_crossing_low_stock():
    space, _, machine, manager, _ = world("ops-decimal-pool")
    pool = MachineConsumablePool.objects.create(
        makerspace=space, machine=machine, material="PLA", initial_grams="100.00",
        remaining_grams="10.26", low_threshold_grams="10.25",
    )
    notices = NotificationEnvelope.objects.filter(
        makerspace=space, source_kind="machines.consumable_low",
        source_id=str(pool.pk), event="consumable_low",
    )
    assert not notices.exists()

    pool.remaining_grams = "10.24"
    pool.save(update_fields=["remaining_grams"])

    notice = notices.get()
    assert (notice.audience, notice.recipient_id) == ("staff", manager.pk)
    assert source_eligible(notice)
    pool.refresh_from_db()
    assert (pool.remaining_grams, pool.low_threshold_grams) == (Decimal("10.24"), Decimal("10.25"))

    pool.remaining_grams = "10.23"
    pool.save(update_fields=["remaining_grams"])
    assert list(notices.values_list("pk", flat=True)) == [notice.pk]


@pytest.mark.django_db
def test_pool_initial_grams_accepts_equivalent_string_but_refuses_a_change():
    space, _, machine, _, _ = world("ops-immutable-pool")
    pool = MachineConsumablePool.objects.create(
        makerspace=space, machine=machine, material="PLA", initial_grams="100.00",
        remaining_grams="100.00",
    )

    pool.initial_grams = "100.0"
    pool.save(update_fields=["initial_grams"])
    pool.refresh_from_db()
    assert pool.initial_grams == Decimal("100.00")

    pool.initial_grams = "100.01"
    with pytest.raises(RuntimeError) as error:
        pool.save(update_fields=["initial_grams"])
    assert str(error.value) == "MachineConsumablePool initial grams are immutable."
    pool.refresh_from_db()
    assert pool.initial_grams == Decimal("100.00")

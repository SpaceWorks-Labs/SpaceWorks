"""stock-once L2: a pool correction and a machine use are booked once per Idempotency-Key.

The first tests need no database: they call the real functions with a log in memory. The last two go through HTTP.
"""

from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.urls import reverse

from apps.audit import command_retry
from apps.audit.command_retry import IdempotencyConflict
from apps.machines import service_consumable_pools as pools
from apps.machines import service_metering, services_consumables
from apps.machines.models import Machine, MachineConsumable, MachineConsumableAdjustment, MachineConsumablePool
from apps.machines.service_errors import ConsumablePoolRetired

ACTOR = SimpleNamespace(pk=3)
OTHER = SimpleNamespace(pk=4)


class Log:
    """The audit log: `record` writes, `objects.filter(...).first()` reads, as the real functions call them."""

    def __init__(self):
        self.rows, self.objects = [], self

    def record(self, actor, action, *, makerspace=None, target=None, target_type="", meta=None):
        self.rows.append(SimpleNamespace(
            makerspace_id=getattr(makerspace, "pk", None), action=action, target_type=target._meta.label_lower,
            target_id=str(target.pk), meta=dict(meta or {})))

    def filter(self, *, action__in, **wanted):
        def fits(row):
            return row.action in action__in and all(
                (row.meta.get(name[6:]) if name.startswith("meta__") else getattr(row, name)) == value
                for name, value in wanted.items())
        found = [row for row in self.rows if fits(row)]
        return SimpleNamespace(first=lambda: found[0] if found else None)


@pytest.fixture
def log(monkeypatch):
    log = Log()
    monkeypatch.setattr(command_retry, "AuditLog", log)
    return log


@pytest.fixture
def pool(monkeypatch, log):
    row = MachineConsumablePool(pk=9, makerspace_id=1, unit="grams", initial_grams=Decimal("100"),
                                remaining_grams=Decimal("50"), is_active=True)
    row._state.fields_cache["makerspace"] = SimpleNamespace(pk=1)
    ids = iter(range(100, 200))
    monkeypatch.setattr(row, "save", lambda **_kwargs: None)
    monkeypatch.setattr(pools, "_locked_pool", lambda _pool: row)
    monkeypatch.setattr(service_metering, "MachineConsumableAdjustment", SimpleNamespace(
        Kind=MachineConsumableAdjustment.Kind, objects=SimpleNamespace(
            create=lambda **values: SimpleNamespace(pk=next(ids), _meta=MachineConsumableAdjustment._meta))))
    monkeypatch.setattr(service_metering, "rearm", lambda *args: None)
    monkeypatch.setattr(service_metering, "audit", log)
    monkeypatch.setattr("apps.machines.low_stock.maybe_flag_low_stock", lambda *args: None)
    return row


def correct(pool, delta, key="", actor=ACTOR, reason="Count"):
    return pools.correct_pool.__wrapped__(pool, actor, quantity_delta=delta, reason=reason, idempotency_key=key)


def test_a_repeated_pool_correction_is_booked_once(pool, log):
    assert correct(pool, "-12.5", "k1").remaining_grams == Decimal("37.50")
    assert correct(pool, "-12.50", "k1").remaining_grams == Decimal("37.50")
    assert len(log.rows) == 1
    # A new key, and an older client without one, still book.
    correct(pool, "-12.5", "k2")
    correct(pool, "-12.5")
    assert pool.remaining_grams == Decimal("12.50") and len(log.rows) == 3
    assert "retry_key" not in log.rows[-1].meta


def test_a_key_is_never_reused_for_another_correction_or_person(pool, log):
    correct(pool, "-10", "k1")
    for repeat in (lambda: correct(pool, "-11", "k1"), lambda: correct(pool, "-10", "k1", reason="Other"),
                   lambda: correct(pool, "-10", "k1", actor=OTHER)):
        with pytest.raises(IdempotencyConflict) as refused:
            repeat()
        assert refused.value.status_code == 409 and refused.value.detail["code"] == "idempotency_conflict"
    assert pool.remaining_grams == Decimal("40.00") and len(log.rows) == 1


def test_a_repeat_is_answered_after_the_pool_was_retired_but_a_new_correction_is_not(pool):
    correct(pool, "-10", "k1")
    pool.is_active = False
    assert correct(pool, "-10", "k1").remaining_grams == Decimal("40.00")
    with pytest.raises(ConsumablePoolRetired):
        correct(pool, "-10", "k2")


@pytest.fixture
def spool(monkeypatch, log):
    machine = Machine(pk=5, makerspace_id=1, name="Form 3", is_active=True)
    machine._state.fields_cache["makerspace"] = SimpleNamespace(pk=1)
    row = MachineConsumable(pk=12, machine_id=5, measurement="grams", label="Resin", remaining=Decimal("100"))
    monkeypatch.setattr(row, "save", lambda **_kwargs: None)
    chain = SimpleNamespace(get=lambda: machine, first=lambda: row)
    chain.filter = chain.select_for_update = chain.select_related = lambda *args, **kwargs: chain
    monkeypatch.setattr(services_consumables, "Machine", SimpleNamespace(objects=chain))
    monkeypatch.setattr(services_consumables, "lock_related_makerspaces", lambda *args, **kwargs: chain)
    monkeypatch.setattr(services_consumables, "MachineConsumable", SimpleNamespace(
        objects=chain, Measurement=MachineConsumable.Measurement, _meta=MachineConsumable._meta))
    monkeypatch.setattr(services_consumables.access, "can_operate_machine", lambda *args: True)
    monkeypatch.setattr(services_consumables, "rearm", lambda *args: None)
    monkeypatch.setattr("apps.separability.registry.runtime_active", lambda _name: False)
    monkeypatch.setattr(services_consumables, "record", log.record)
    return SimpleNamespace(machine=machine, row=row)


def use(spool, quantity, key="", consumable=None):
    return services_consumables.log_consumption.__wrapped__(
        spool.machine, ACTOR, consumable or spool.row, Decimal(quantity), idempotency_key=key)


def test_a_repeated_machine_use_is_booked_once(spool, log):
    assert use(spool, "20", "k1").remaining == Decimal("80")
    spool.machine.is_active = False  # retired since: the repeat is still answered as saved
    assert use(spool, "20.00", "k1").remaining == Decimal("80")
    spool.machine.is_active = True
    assert len(log.rows) == 1
    with pytest.raises(IdempotencyConflict):
        use(spool, "21", "k1")
    with pytest.raises(IdempotencyConflict):
        use(spool, "20", "k1", consumable=SimpleNamespace(pk=13))
    use(spool, "20", "k2")
    use(spool, "20")
    assert spool.row.remaining == Decimal("40") and len(log.rows) == 3


@pytest.mark.django_db
def test_both_routes_book_once_per_key():
    from tests.test_machines import _consumption_url, authenticated_client, make_machine, make_member, make_space

    space = make_space("stock-once")
    space.enabled_modules = sorted({*space.enabled_modules, "machines", "machine_service"})
    space.save(update_fields=["enabled_modules"])
    client = authenticated_client(make_member("stock-once-manager", space))
    machine = make_machine(space)
    row = MachineConsumable.objects.create(machine=machine, measurement="grams", label="Resin", remaining="100")
    pool = MachineConsumablePool.objects.create(makerspace=space, material="PLA", initial_grams="100", remaining_grams="50")
    correction = reverse("admin-machine-service-printer-pool-adjustments", args=[pool.pk])
    for url, body in ((_consumption_url(machine, row.pk), {"quantity": "20"}),
                      (correction, {"quantity_delta": "-10", "reason": "Count"})):
        answers = [client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="same-key") for _ in range(2)]
        assert [answer.status_code for answer in answers] == [200, 200], answers[0].data
        assert answers[0].data == answers[1].data
        changed = {**body, next(iter(body)): "-5" if "reason" in body else "5"}
        refused = client.post(url, changed, format="json", HTTP_IDEMPOTENCY_KEY="same-key")
        assert (refused.status_code, refused.data["code"]) == (409, "idempotency_conflict")
    row.refresh_from_db()
    pool.refresh_from_db()
    assert (row.remaining, pool.remaining_grams) == (Decimal("80.00"), Decimal("40.00"))
    assert pool.adjustments.count() == 1

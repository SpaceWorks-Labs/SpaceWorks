"""0007 stamps a to-buy item's machine type ONLY from its ordered durable provenance, and its reverse clears it.

Run against 0007's own historical registry with no schema rewind (decision 1509): rewinding procurement here
unapplies unordered cross-app siblings whose reverse states Django rebuilds from the forward plan, so the rewind
fails on columns the backward plan already dropped (see test_walk_in_email_migration_p7_deep). The provenance rows
are built through today's models (older models lack NOT NULL columns added since), with `machine_type` reset to
NULL, the pre-0007 state. Every column the two functions read or write -- ToBuyItem's resulting_machine,
source_pool, resulting_pool and machine_type, Machine.machine_type and MachineConsumablePool.machine -- is still on
today's tables, and no column of the historical ToBuyItem, Machine, MachineType or MachineConsumablePool was removed
or renamed since (procurement after 0007 and machines after 0020 remove none of them).
"""
from importlib import import_module

import pytest
from django.db import connection
from django.db.migrations.loader import MigrationLoader

from apps.machines.models import Machine, MachineConsumablePool as Pool, MachineType
from apps.makerspaces.models import Makerspace
from apps.procurement.models import ToBuyItem

migration = import_module("apps.procurement.migrations.0007_tobuyitem_machine_type")
pytestmark = pytest.mark.django_db


def _columns(model):
    with connection.cursor() as cursor:
        return {column.name for column in connection.introspection.get_table_description(cursor, model._meta.db_table)}


def test_machine_type_backfill_uses_only_ordered_durable_provenance_and_reverses():
    # RunPython sees the state after 0007's AddField; RunPython itself changes no state.
    registry = MigrationLoader(connection).project_state(("procurement", "0007_tobuyitem_machine_type"), at_end=True).apps
    for label in ("procurement.ToBuyItem", "machines.Machine", "machines.MachineType", "machines.MachineConsumablePool"):
        historical = registry.get_model(label)
        assert {field.column for field in historical._meta.concrete_fields} <= _columns(historical), label

    space = Makerspace.objects.create(name="Migration lab", slug="migration-lab")
    result_type = MachineType.objects.create(
        makerspace=space, slug="result-type", name="Result type"
    )
    source_type = MachineType.objects.create(
        makerspace=space, slug="source-type", name="Source type"
    )
    pool_type = MachineType.objects.create(
        makerspace=space, slug="pool-type", name="Pool type"
    )
    result_machine = Machine.objects.create(
        makerspace=space, machine_type=result_type, name="Result machine"
    )
    source_machine = Machine.objects.create(
        makerspace=space, machine_type=source_type, name="Source machine"
    )
    pool_machine = Machine.objects.create(
        makerspace=space, machine_type=pool_type, name="Pool machine"
    )

    def pool(name, machine=None):
        return Pool.objects.create(
            makerspace=space,
            machine=machine,
            material=name,
            initial_grams="100.00",
            remaining_grams="100.00",
        )

    source_pool = pool("source", source_machine)
    resulting_pool = pool("resulting", pool_machine)
    shared_pool = pool("shared")
    rows = {
        "result": ToBuyItem.objects.create(
            makerspace=space,
            kind="printing",
            name="result",
            resulting_machine=result_machine,
        ),
        "source": ToBuyItem.objects.create(
            makerspace=space,
            kind="printing",
            name="source",
            source_pool=source_pool,
        ),
        "pool": ToBuyItem.objects.create(
            makerspace=space,
            kind="printing",
            name="pool",
            resulting_pool=resulting_pool,
        ),
        "priority": ToBuyItem.objects.create(
            makerspace=space,
            kind="printing",
            name="priority",
            resulting_machine=result_machine,
            source_pool=source_pool,
            resulting_pool=resulting_pool,
        ),
        "shared": ToBuyItem.objects.create(
            makerspace=space,
            kind="printing",
            name="Filament restock: guessed name must not count",
            source_pool=shared_pool,
        ),
        "none": ToBuyItem.objects.create(
            makerspace=space,
            kind="printing",
            name="3D printer-looking name must not count",
        ),
    }

    ToBuyItem.objects.filter(pk__in=[row.pk for row in rows.values()]).update(machine_type=None)  # pre-0007

    migration.backfill_machine_type(registry, None)

    stamped = {key: ToBuyItem.objects.get(pk=row.pk).machine_type_id for key, row in rows.items()}
    assert stamped == {
        "result": result_type.pk,
        "source": source_type.pk,
        "pool": pool_type.pk,
        "priority": result_type.pk,
        "shared": None,
        "none": None,
    }

    # The explicit NULL-clearing reverse, which runs before Django removes the column.
    migration.clear_machine_type(registry, None)
    assert set(ToBuyItem.objects.filter(pk__in=[row.pk for row in rows.values()]).values_list(
        "machine_type_id", flat=True)) == {None}

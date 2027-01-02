"""Exercise the machine-service schema and data upgrade in a disposable schema.

Moved from tests/test_machine_service_models.py, which now carries the bounded form (decision 474).
"""
from uuid import uuid4

import pytest
from django.db import connection, transaction
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.state import ModelState, ProjectState


@pytest.mark.django_db(transaction=True)
def test_machine_service_migrations_upgrade_from_real_heads_deep():
    from_target = [
        ("machines", "0007_machine_usage_time_index"),
        ("makerspaces", "0039_seed_and_backfill_roles"),
    ]
    target = [
        ("machines", "0008_machine_service_requests"),
        ("makerspaces", "0040_machine_service_module"),
    ]
    loader = MigrationLoader(connection)
    before = loader.project_state(from_target)
    old_apps = before.apps
    OldMakerspace = old_apps.get_model("makerspaces", "Makerspace")
    OldMachineType = old_apps.get_model("machines", "MachineType")
    OldMachine = old_apps.get_model("machines", "Machine")

    # Keep unused FK endpoints local, including the retired PrintPrinter table.
    stubs = {}
    for label in ("accounts.User", "inventory.InventoryProduct", "printing.PrintPrinter"):
        model = old_apps.get_model(label)
        pk = model._meta.pk
        stubs[model._meta.app_label, model._meta.model_name] = ModelState(
            model._meta.app_label, model._meta.object_name, [(pk.name, pk.clone())],
            options={"db_table": model._meta.db_table},
        )
    stub_apps = ProjectState(stubs).apps
    schema = connection.ops.quote_name(f"machine_service_migration_{uuid4().hex}")

    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(f"CREATE SCHEMA {schema}")
            cursor.execute(f"SET LOCAL search_path TO {schema}, public")
        with connection.schema_editor() as editor:
            for model in (
                *stub_apps.get_models(), OldMakerspace,
                OldMachineType, OldMachine, old_apps.get_model("machines", "MachineConsumable"),
            ):
                editor.create_model(model)

        makerspace = OldMakerspace.objects.create(
            name="Migration service", slug="migration-service", enabled_modules=["machines"]
        )
        machine_type = OldMachineType.objects.create(
            makerspace_id=makerspace.id, slug="migration-service", name="Migration service"
        )
        OldMachine.objects.create(makerspace_id=makerspace.id, machine_type_id=machine_type.id, name="Migrated")

        after = before.clone()
        with connection.schema_editor() as editor:
            editor.execute("SET CONSTRAINTS ALL IMMEDIATE")
            for node in target:
                loader.disk_migrations[node].apply(after, editor)
        new_apps = after.apps
        NewMakerspace = new_apps.get_model("makerspaces", "Makerspace")
        assert new_apps.get_model("machines", "MachineServiceRequest").objects.count() == 0
        assert new_apps.get_model("machines", "ServiceBucket").objects.count() == 0
        assert "machine_service" in NewMakerspace.objects.get(pk=makerspace.id).enabled_modules
        transaction.set_rollback(True)

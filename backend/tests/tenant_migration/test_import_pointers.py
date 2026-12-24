"""Pointers to rows that go in later are set afterwards, by the import as by the restore (B08-r2 F1)."""
import re

from django.apps import apps

from apps.backup.space_restore_guards import DEFERRED_POINTERS as RESTORE_POINTERS
from apps.tenant_migration.catalog_reimbursements import PORTABLE_MODELS
from apps.tenant_migration.dependency_order import DEFERRED_POINTERS, exported_models_in_dependency_order
from apps.tenant_migration.import_pointers import PointerDeferral
from apps.tenant_migration.page_pointer_fixups import PAGE_POINTERS
from tests.backup.migration_guards import before_insert_guards, tables_read

# The guard compares only an application that is already there; an absent one passes.
PASSES_WHEN_ABSENT = {("events.ApplicationDecision", "application")}


def test_a_submitted_project_goes_in_before_its_snapshot_and_is_pointed_at_it_afterwards():
    model = apps.get_model("events.HackathonSubmission")
    deferral = PointerDeferral(exported_models_in_dependency_order(apps))
    row = {field.column: None for field in model._meta.local_concrete_fields} | {"id": 7, "current_snapshot_id": 9}
    deferral.defer(model, row)
    assert row["current_snapshot_id"] is None
    assert deferral.pending == [(model, 7, "current_snapshot_id", 9)]


def test_both_paths_use_one_list_of_real_nullable_keys():
    assert RESTORE_POINTERS is DEFERRED_POINTERS
    for label, names in DEFERRED_POINTERS.items():
        for name in names:
            field = apps.get_model(label)._meta.get_field(name)
            assert field.is_relation and field.null, (label, name)


def test_every_forward_pointer_an_insert_guard_checks_is_set_afterwards():
    ordered = exported_models_in_dependency_order(apps)
    position = {model._meta.label: index for index, model in enumerate(ordered)}
    by_table = {model._meta.db_table: model for model in ordered}
    unset = set()
    for (table, _function), body in before_insert_guards().items():
        model = by_table.get(table)
        if model is None:
            continue
        label, read = model._meta.label, tables_read(body)
        for field in model._meta.local_concrete_fields:
            target = field.related_model if field.is_relation else None
            if (target is None or position.get(target._meta.label, -1) <= position[label]
                    or target._meta.db_table not in read
                    or not re.search(rf"\bNEW\.{field.column}\b", body)):
                continue
            edge = (label, field.name)
            if not (field.name in DEFERRED_POINTERS.get(label, ()) or label in PORTABLE_MODELS
                    or edge in PAGE_POINTERS or edge in PASSES_WHEN_ABSENT):
                unset.add(edge)
    assert unset == set()

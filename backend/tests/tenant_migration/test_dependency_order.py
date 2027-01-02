from types import SimpleNamespace

import pytest
from django.apps import apps

from apps.events.models import Event, EventRegistration
from apps.tenant_migration.dependency_order import (
    exported_models_in_dependency_order,
    topologically_sort_models,
)
from apps.tenant_migration.insertion_errors import DependencyCycleError


def test_derived_order_places_referenced_model_before_referrer():
    labels = [model._meta.label for model in exported_models_in_dependency_order(apps)]
    assert labels.index(Event._meta.label) < labels.index(EventRegistration._meta.label)


def test_synthetic_dependency_cycle_names_every_member():
    first = SimpleNamespace()
    second = SimpleNamespace()
    # Fields carry model/name like Django's: the pages programme consults them to skip
    # reviewed deferred page pointers before counting an FK as an insertion dependency.
    first._meta = SimpleNamespace(
        label="synthetic.First",
        local_concrete_fields=[
            SimpleNamespace(model=first, name="second", is_relation=True, related_model=second)
        ],
    )
    second._meta = SimpleNamespace(
        label="synthetic.Second",
        local_concrete_fields=[
            SimpleNamespace(model=second, name="first", is_relation=True, related_model=first)
        ],
    )

    with pytest.raises(DependencyCycleError) as exc_info:
        topologically_sort_models([first, second])

    assert "synthetic.First" in str(exc_info.value)
    assert "synthetic.Second" in str(exc_info.value)


# Rows whose insert guard reads a table that no foreign key names (decision 2202, backend-B16 lead).
READ_WITHOUT_A_KEY = {
    "events.EventAttendanceCorrection": {"events.EventCheckInEvent"},
    "events.GalleryConsentItem": {"events.SnapshotAsset", "events.SnapshotLink"},
    "events.GalleryEntryAsset": {"events.SnapshotAsset", "events.SnapshotLink"},
    "events.GalleryEntryLink": {"events.SnapshotAsset", "events.SnapshotLink"},
}


def test_an_import_inserts_rows_after_the_tables_their_guard_reads():
    labels = [model._meta.label for model in exported_models_in_dependency_order(apps)]
    late = {(label, target) for label, targets in READ_WITHOUT_A_KEY.items()
            for target in targets if labels.index(target) > labels.index(label)}
    assert late == set()


def test_no_required_reference_goes_in_after_its_row():
    """The added order rules must not push a row in front of one it cannot exist without."""
    from apps.tenant_migration.dependency_order import concrete_fk_dependencies

    models = exported_models_in_dependency_order(apps)
    position = {model._meta.label: index for index, model in enumerate(models)}
    assert len(position) == len(models)
    required = concrete_fk_dependencies(models, include_nullable=False)
    assert not [(label, target) for label, targets in required.items()
                for target in targets if position[target] > position[label]]

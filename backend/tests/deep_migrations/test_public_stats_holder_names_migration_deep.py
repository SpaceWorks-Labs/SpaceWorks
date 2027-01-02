"""0060 turns holder names ON for existing makerspaces, while new ones default OFF; its reverse turns them off.

Run against 0060's own historical registry with no schema rewind (decision 1509): rewinding makerspaces about a
hundred migrations unapplies unordered cross-app siblings whose reverse states Django rebuilds from the forward
plan, so the rewind fails on columns the backward plan already dropped (see test_walk_in_email_migration_p7_deep).
Rows are created through today's model, because the 0059-era model lacks NOT NULL columns added since; the data
functions only write `public_stats_show_holder_names`, which is still on the table.
"""
from importlib import import_module

import pytest
from django.db import connection
from django.db.migrations.loader import MigrationLoader

from apps.makerspaces.models import Makerspace

migration = import_module("apps.makerspaces.migrations.0060_makerspace_public_stats_show_holder_names")
pytestmark = pytest.mark.django_db


def test_existing_makerspaces_enable_holder_names_but_new_ones_default_off():
    # RunPython sees the state after the migration's AddField; RunPython itself changes no state.
    registry = MigrationLoader(connection).project_state(
        ("makerspaces", "0060_makerspace_public_stats_show_holder_names"), at_end=True).apps
    field = registry.get_model("makerspaces", "Makerspace")._meta.get_field("public_stats_show_holder_names")
    assert field.default is False
    existing = Makerspace.objects.create(name="Existing private stats space", slug="existing-private-stats-space",
                                         public_stats_enabled=False)
    Makerspace.objects.filter(pk=existing.pk).update(public_stats_show_holder_names=False)  # the pre-0060 column default

    migration.enable_holder_names(registry, None)

    assert Makerspace.objects.get(pk=existing.pk).public_stats_show_holder_names is True
    created_after_upgrade = Makerspace.objects.create(name="New holder-private space", slug="new-holder-private-space")
    assert created_after_upgrade.public_stats_show_holder_names is False

    # The RunPython reverse.
    migration.disable_holder_names(registry, None)
    assert Makerspace.objects.get(pk=existing.pk).public_stats_show_holder_names is False

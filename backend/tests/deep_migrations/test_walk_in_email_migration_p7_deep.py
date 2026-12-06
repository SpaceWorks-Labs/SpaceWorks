"""0016 clears a walk-in's verified-email stamp and keeps a real account's, run against 0016's OWN historical registry.

This file used to rewind accounts to 0015 and replay forward. On today's graph that rewind can no longer run:
unapplying back to 0015 unapplies a large cross-app slice, including makerspaces 0120_public_stats_settings and
machines 0031_l12_job_flow, which are unordered siblings (0031 depends on makerspaces 0118 only). The forward
plan places 0120 first, so Django rebuilds 0031's reverse state WITH public_stats_sections, while the backward
plan has already dropped that column; 0031's unbackfill then fails with UndefinedColumn. So the proof now calls
0016's RunPython function directly with the registry Django would hand it (the state just before 0016), with no
schema rewind. The rows are created through today's model: the 0015-era model lacks NOT NULL columns added
since, while 0016's function only reads `is_walk_in` and writes `email_verified_at`, both still on the table.
The live-registry bounded form is tests/accounts/test_walk_in_email_migration_p7.py.
"""
from importlib import import_module

import pytest
from django.db import connection
from django.db.migrations.loader import MigrationLoader
from django.utils import timezone

from apps.accounts.models import User

migration = import_module("apps.accounts.migrations.0016_clear_walk_in_email_verification")


@pytest.mark.django_db(transaction=True)
def test_walk_in_email_verification_is_cleared_by_migration():
    registry = MigrationLoader(connection).project_state(
        ("accounts", "0016_clear_walk_in_email_verification"), at_end=False).apps
    HistoricalUser = registry.get_model("accounts", "User")
    assert {"is_walk_in", "email_verified_at"} <= {field.name for field in HistoricalUser._meta.fields}
    stamp = timezone.now()
    walk_in = User.objects.create(username="migration-walk-in-email", email="walk-in-migration@example.test",
                                  password="!")
    account = User.objects.create(username="migration-real-account-email", email="account-migration@example.test",
                                  password="!")
    # The historical state 0016 repairs: a walk-in carrying a verified-email stamp beside a real verified account.
    User.objects.filter(pk=walk_in.pk).update(is_walk_in=True, email_verified_at=stamp)
    User.objects.filter(pk=account.pk).update(is_walk_in=False, email_verified_at=stamp)

    migration.clear_walk_in_email_verification(registry, None)

    assert User.objects.get(pk=walk_in.pk).email_verified_at is None
    assert User.objects.get(pk=account.pk).email_verified_at == stamp

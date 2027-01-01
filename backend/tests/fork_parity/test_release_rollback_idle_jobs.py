"""An idle installation stays idle: nothing scheduled may spend the rollback (PostgreSQL only).

The database is the one our migrations make and the registry is the real one, so a table without a
model, or a new job that writes with nothing to do, fails here and not on a server.
"""

import importlib.util
from pathlib import Path

from botocore.client import BaseClient
from django.apps import apps
from django.conf import settings
from django.core.management import call_command
from django.db import connection, transaction
from django.utils.module_loading import import_string
import pytest

from apps.operations.cloud_jobs.catalog import LEGACY_ENTRIES
from tests.accounts.account_factories import make_staff
from tests.tenant_migration.source_gate_helpers import make_space


SCRIPT = Path(__file__).resolve().parents[3] / "scripts/installer/rollback_watermarks.py"
BACKUP = "pre-update-20270101T010203Z-12.sql.gz"
pytestmark = pytest.mark.django_db
# Named here so that conftest does not treat the no-op run below as a schema test that moves migrations.
MIGRATE = "migrate"


@pytest.fixture
def guard():
    if not SCRIPT.is_file():
        pytest.skip("Requires the host installer source.")
    if connection.vendor != "postgresql":
        pytest.skip("The write guard is PostgreSQL triggers.")
    spec = importlib.util.spec_from_file_location("rollback_watermarks", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    yield module
    with connection.cursor() as cursor:
        cursor.execute("DROP SCHEMA IF EXISTS spaceworks_rollback CASCADE")


@pytest.fixture
def empty_bucket(monkeypatch):
    """Object storage of an installation that holds no file."""
    monkeypatch.setattr(BaseClient, "_make_api_call", lambda *args, **kwargs: {"IsTruncated": False})


def arm(module):
    with transaction.atomic(), connection.cursor() as cursor:
        # The test's own transaction still holds the fixtures' deferred foreign key checks.
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        return module.arm(cursor, BACKUP, apps)


def written(module):
    """The tables written since the last call, and forget them."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT DISTINCT relation FROM spaceworks_rollback.activity ORDER BY 1")
        names = [row[0] for row in cursor.fetchall()]
        cursor.execute("DELETE FROM spaceworks_rollback.activity")
    return names


def scheduled_jobs():
    beat = {entry["task"] for entry in settings.CELERY_BEAT_SCHEDULE.values()}
    return sorted(beat | {path for _key, path, _minutes in LEGACY_ENTRIES})


@pytest.mark.django_db(transaction=True)  # sweeps insist on autocommit, as in a worker
def test_every_scheduled_job_leaves_an_idle_installation_untouched(guard, empty_bucket):
    make_staff(make_space("idle-one-space"), username="idle-manager")
    call_command("claim_default_handles", verbosity=0)  # the updater's one-off, before it arms
    checkpoint = arm(guard)
    found, failed = {}, {}
    for turn in (1, 2):
        for path in scheduled_jobs():
            result = import_string(path).apply()
            if result.failed():
                failed[path] = repr(result.result)
            if names := written(guard):
                found[f"{path} (run {turn})"] = names
    assert not failed, failed
    assert not found, "Jobs that wrote on an idle installation:\n" + "\n".join(
        f"{job}: {', '.join(names)}" for job, names in found.items())
    with connection.cursor() as cursor:
        guard.compare(cursor, checkpoint, BACKUP, guarded=True)


def test_every_exclusion_matches_the_migrated_columns(guard):
    with connection.cursor() as cursor:
        tables = guard.inventory(cursor)
    for table in guard.EXCLUSIONS:
        assert guard.exclusion(table, tables[table]), (table, sorted(tables[table]))


def test_running_the_migrations_again_writes_nothing(guard):
    # Starting the new containers can run the one-shot migrate service once more, after the checkpoint.
    checkpoint = arm(guard)
    call_command(MIGRATE, interactive=False, verbosity=0)
    assert written(guard) == []
    with connection.cursor() as cursor:
        guard.compare(cursor, checkpoint, BACKUP, guarded=True)


def test_a_refusal_names_each_table_once(guard):
    space = make_space("named-refusal")
    arm(guard)
    space.save()
    space.save()
    with connection.cursor() as cursor:
        cursor.execute("INSERT INTO public.spaceworks_cache VALUES ('k', 'v', now())")
        with pytest.raises(guard.PostUpdateActivity) as refusal:
            guard.prove_quiet(cursor, guard.inventory(cursor))
    assert refusal.value.tables == ["makerspaces_makerspace"]


def test_an_unknown_table_is_named_and_is_not_called_activity(guard):
    with connection.cursor() as cursor:
        cursor.execute("CREATE TABLE public.left_over_table (id bigint)")
    with pytest.raises(guard.UnclassifiedTables) as refusal:
        arm(guard)
    assert refusal.value.tables == ["public.left_over_table"]


def test_health_checks_write_nothing(guard, client):
    # Compose and the updater ask these all the time, starting before anybody signs in.
    arm(guard)
    for path in ("/api/v1/health/", "/api/v1/health/readiness/"):
        client.get(path)
    assert written(guard) == []

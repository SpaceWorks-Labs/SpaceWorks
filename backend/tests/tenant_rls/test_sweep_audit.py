"""A sweep that wrote is audited; one that only read is logged; in doubt it wrote (decision 2461)."""
from collections import Counter
import logging
from types import SimpleNamespace

import pytest
from django.db import connection

from apps.audit.models import AuditLog
from apps.tenant_rls import sweep_watch
from apps.tenant_rls.capabilities import SWEEPS_AUDITED_ON_WRITE, TASK_CAPABILITIES
from apps.tenant_rls.wrapper import install, rls_execute_wrapper

SWEEP = "apps.integrations.notification_tasks.sweep_notification_outbox"

READS = [
    'SELECT "a"."id" FROM "a" WHERE ("a"."x" IN (%s) AND "a"."note" = \'delete\') FOR UPDATE SKIP LOCKED',
    '/* update */ SELECT COUNT(*) FROM "a" -- insert later',
    "SELECT set_config('app.x', '', true); SELECT MAX(\"a\".\"id\") FROM \"a\"",
    'SAVEPOINT "s1"',
    'INSERT INTO "spaceworks_cache" (cache_key, value, expires) VALUES (%s, %s, %s)',
    'UPDATE "operations_periodictaskrun" SET "last_run_at" = %s',
]
WRITES = [
    'INSERT INTO "a" ("x") VALUES (%s)',
    '  /* c */ -- d\n UPDATE "a" SET "x" = 1',
    'WITH due AS (SELECT 1) DELETE FROM "a"',
    'with moved as (delete from a returning *) insert into b select * from moved',
    'MERGE INTO a USING b ON a.id = b.id WHEN MATCHED THEN DELETE',
    'COPY "a" FROM STDIN',
    'TRUNCATE "a"',
    'SELECT * INTO "b" FROM "a"',
    "SELECT nextval('a_id_seq')",
    'SELECT spaceworks_mark_returned(%s)',
    'SELECT "public"."anything"()',
    'SELECT 1; DELETE FROM "a"',
    'UPDATE "spaceworks_cache" SET value = %s; DELETE FROM "a"',
    "SELECT E'\\''; DELETE FROM a --'",
    "DO $$ BEGIN END $$",
    object(),
]


@pytest.mark.parametrize("sql", READS)
def test_a_plain_read_is_a_read(sql):
    assert not sweep_watch.may_write(sql)


@pytest.mark.parametrize("sql", WRITES)
def test_anything_else_counts_as_written(sql):
    assert sweep_watch.may_write(sql)


def run(statement=None, many=None, state="SUCCESS"):
    sweep_watch.start("t1")
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
        if statement:
            cursor.execute(statement)
        if many:
            cursor.executemany(many, [[1], [2]])
    sweep_watch.finish("t1", SWEEP, state)
    return AuditLog.objects.filter(action="rls.capability_used", meta__path=SWEEP).count()


@pytest.fixture
def every_use_recorded(monkeypatch):
    monkeypatch.setattr("apps.tenant_rls.capabilities._counts", Counter())


@pytest.mark.django_db
def test_a_run_that_only_read_leaves_a_log_line_each_time_and_no_row(every_use_recorded, caplog):
    assert SWEEP in SWEEPS_AUDITED_ON_WRITE
    with caplog.at_level(logging.INFO, logger=sweep_watch.__name__):
        assert run() == 0
        assert run() == 0
    lines = [record for record in caplog.records if record.getMessage().startswith("rls_sweep_nothing_written")]
    assert len(lines) == 2
    assert lines[0].sweep_task == SWEEP
    assert lines[0].capability == TASK_CAPABILITIES[SWEEP]
    assert lines[0].duration_ms >= 0 and lines[0].result == "nothing written"


@pytest.mark.django_db
@pytest.mark.parametrize("kwargs", [
    {"statement": "WITH none AS (SELECT 1) SELECT * FROM none"},
    {"many": "UPDATE audit_auditlog SET id = id WHERE id = -%s"},
    {"state": "FAILURE"},
])
def test_a_run_that_may_have_written_is_audited(every_use_recorded, kwargs):
    assert run(**kwargs) == 1


@pytest.mark.django_db
def test_a_connection_opened_elsewhere_counts_as_written(every_use_recorded):
    sweep_watch.start("t1")
    sweep_watch._connection_opened(sender=None, connection=SimpleNamespace())
    sweep_watch.finish("t1", SWEEP, "SUCCESS")
    assert AuditLog.objects.filter(action="rls.capability_used").count() == 1


def test_the_watcher_leaves_the_rls_wrapper_of_a_connection_opened_during_the_run():
    wrappers = connection.execute_wrappers
    before = list(wrappers)
    try:
        wrappers.clear()
        sweep_watch.start("t1")
        install(connection=connection)  # what opening the connection does, after the run began
        sweep_watch._running.pop("t1")
        watch = wrappers[0]
        assert wrappers == [watch, rls_execute_wrapper]
        sweep_watch._running["t1"] = watch
        sweep_watch.finish("t1", SWEEP, "SUCCESS")
        assert wrappers == [rls_execute_wrapper]
    finally:
        wrappers[:] = before

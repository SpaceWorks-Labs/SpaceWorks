"""Persisted-worker registry census and bounded import source-integrity contracts."""
import time
import uuid
from datetime import timedelta
from importlib import import_module

import pytest
from django.utils import timezone

from apps.admin_api import cloud_work
from apps.admin_api.models import BulkImportJob
from apps.audit.models import AuditLog
from apps.inventory.models import InventoryProduct
from apps.operations.cloud_jobs.contracts import ChunkContext, GuardLost
from apps.operations.cloud_jobs.outcomes import TaskReportedFailure
from apps.operations.cloud_jobs.task_sources import TASK_SOURCES
from apps.operations.cloud_jobs.work import WORK
from apps.operations.cloud_jobs.work_adapters import execute
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from tests.inventory.test_import_census_cx9_wp1r3d import ROW, domain, import_world
from tests.modules.switch_matrix_object_helpers import rolled_back
from tests.modules.test_switch_matrix_objects_rest_support import switch

pytestmark = [pytest.mark.django_db, pytest.mark.area_bulk_import]


def context():
    return ChunkContext(deadline=time.monotonic() + 30, fence=lambda: None,
                        checkpoint={}, attempt_id=uuid.uuid4(), generation=1, limit=25)


def test_every_registered_import_worker_has_a_replay_and_gate_case():
    rows = [work for work in WORK if work.model == BulkImportJob._meta.label]
    assert [(work.key, work.task, work.operation) for work in rows] == [(
        "bulk-import", "apps.admin_api.tasks.process_bulk_import_job", "bulk_import")]
    sources = {path: spec for path, spec in TASK_SOURCES.items()
               if path.startswith("apps.admin_api.")}
    # Payload retention is the other import task: a platform sweep, not a replayable worker.
    assert set(sources) == {rows[0].task, "apps.admin_api.tasks.purge_expired_import_payloads"}
    assert (sources[rows[0].task].kind, sources[rows[0].task].source) == ("gated", "bulk_import")
    module, _, name = rows[0].task.rpartition(".")
    assert callable(getattr(import_module(module), name).run)


@pytest.mark.parametrize("native", [False])
def test_bounded_worker_completes_each_registered_mode_and_replay_is_inert(import_world):
    space, _, _, job, _ = import_world
    for mode in BulkImportJob.Mode.values:
        with rolled_back():
            BulkImportJob.objects.filter(pk=job.pk).update(mode=mode)
            ids = set(AuditLog.objects.values_list("pk", flat=True))
            outcome = execute("bulk-import", limit=25, fence=lambda: None, context=context())
            job.refresh_from_db()
            assert (outcome.processed, job.status, job.processed_rows, job.total_rows) == (1, "completed", 1, 1)
            assert InventoryProduct.objects.filter(makerspace=space).count() == int(mode == "apply")
            assert list(AuditLog.objects.exclude(pk__in=ids).values_list("action", flat=True)) == (
                ["inventory.bulk_imported"] if mode == "apply" else [])
            before = domain()
            original = switch(space, "bulk_import")
            assert domain() == before
            switch(space, "bulk_import", original=original)
            assert domain() == before
            outcome = execute("bulk-import", limit=25, fence=lambda: None, context=context())
            assert (outcome.complete, outcome.processed) == (True, 0)
            assert domain() == before


@pytest.mark.parametrize("native", [False])
def test_bounded_worker_source_digest_mismatch_rolls_back_every_row(import_world):
    _, _, _, job, _ = import_world
    BulkImportJob.objects.filter(pk=job.pk).update(mode="apply", result={
        "cloud_checkpoint": {"state": "ready", "sha256": "0" * 64}})
    before = domain()
    with pytest.raises(GuardLost, match="^bulk_import_source_changed$") as raised:
        cloud_work.chunk(context())
    assert raised.value.code == "guard_lost_operator_reconciliation_required"
    assert domain() == before


@pytest.mark.parametrize("native", [False])
def test_bounded_worker_frozen_source_keeps_job_and_physical_stock(import_world):
    space, _, _, _, _ = import_world
    SourceMigrationGate.objects.create(makerspace=space, state=SourceMigrationGate.State.QUIESCED,
        owner_id=SourceMigrationGate.new_owner_id(), heartbeat_at=timezone.now(),
        lease_expires_at=timezone.now() + timedelta(hours=1))
    before = domain()
    result = cloud_work.chunk(context())
    assert (result.complete, result.processed) == (False, 0)
    assert domain() == before


@pytest.mark.parametrize("native", [False])
@pytest.mark.parametrize("key", ["bulk_import", "loans.enabled"])
def test_bounded_worker_rechecks_module_and_inventory_master_before_each_page(import_world, key, monkeypatch):
    space, _, _, job, _ = import_world
    BulkImportJob.objects.filter(pk=job.pk).update(mode="apply", rows=[ROW])
    switch(space, key)
    def unexpected_parse(job):
        raise AssertionError("Disabled import must refuse before source parsing")
    monkeypatch.setattr(cloud_work, "_job_rows", unexpected_parse)
    before = domain()
    with pytest.raises(TaskReportedFailure) as raised:
        execute("bulk-import", limit=25, fence=lambda: None, context=context())
    assert type(raised.value) is TaskReportedFailure
    job.refresh_from_db()
    assert (job.status, job.error, job.processed_rows, job.created_count, job.updated_count) == (
        "failed", "Bulk import is switched off.", 0, 0, 0)
    assert domain()["domain"] == before["domain"]
    failed = domain()
    outcome = execute("bulk-import", limit=25, fence=lambda: None, context=context())
    assert (outcome.complete, outcome.processed) == (True, 0)
    assert domain() == failed


@pytest.mark.parametrize("native", [False])
@pytest.mark.parametrize("key", ["bulk_import", "loans.enabled"])
def test_disable_during_source_parsing_is_rechecked_under_page_lock(import_world, key, monkeypatch):
    space, _, _, job, _ = import_world
    BulkImportJob.objects.filter(pk=job.pk).update(mode="apply")
    before = domain()
    parse = cloud_work._job_rows
    def disable_after_parse(row):
        result = parse(row)
        switch(space, key)
        return result
    monkeypatch.setattr(cloud_work, "_job_rows", disable_after_parse)
    with pytest.raises(TaskReportedFailure) as raised:
        cloud_work.chunk(context())
    assert type(raised.value) is TaskReportedFailure
    job.refresh_from_db()
    assert (job.status, job.error, job.processed_rows, job.created_count, job.updated_count) == (
        "failed", "Bulk import is switched off.", 0, 0, 0)
    assert domain()["domain"] == before["domain"]


@pytest.mark.parametrize("native", [False])
def test_disabled_later_page_preserves_committed_import_progress(import_world):
    space, _, _, job, _ = import_world
    BulkImportJob.objects.filter(pk=job.pk).update(mode="apply", rows=[
        {**ROW, "name": "Page tool %02d" % number} for number in range(26)])
    result = cloud_work.chunk(context())
    assert (result.complete, result.processed) == (False, 25)
    job.refresh_from_db()
    assert (job.status, job.processed_rows, job.created_count, job.updated_count) == ("running", 25, 25, 0)
    switch(space, "bulk_import")
    before = domain()
    with pytest.raises(TaskReportedFailure) as raised:
        cloud_work.chunk(context())
    assert type(raised.value) is TaskReportedFailure
    job.refresh_from_db()
    assert (job.status, job.error, job.processed_rows, job.created_count, job.updated_count) == (
        "failed", "Bulk import is switched off.", 25, 25, 0)
    assert domain()["domain"] == before["domain"]

"""Round 32 lane D shard 12 (decisions 627, 760, 1016): tenant and subject data exports (persisted worlds of ``tests/data_export``), real function bodies.

The archive's time budget is ``remaining = max(0, deadline_at - now)`` seconds on the wall clock, turned into a monotonic deadline (``monotonic() + remaining``) that every row read checks with ``>=``. The monotonic
clock is held constant at 0.0, so the verdict depends only on ``remaining``:

* ``runner.build_archive``                300 s before ``deadline_at`` the export completes (a sub-millisecond remainder would trip the database ``statement_timeout`` first); AT ``deadline_at`` (``remaining == 0``) it is refused with ``ExportDeadlineExceeded``
* ``subject_archive.build_subject_archive``  the same boundary for a member's own export, and its manifest ``snapshot_at`` is the call instant
* ``tasks.run_data_export_task``          (no database) forwards the job id to the export service and reads no clock
Both archive builders need a transaction of their own, so they run as ``TRANSACTIONAL_CASES``.
"""
import zipfile
from datetime import timedelta
from uuid import uuid4

import pytest
from django.db import OperationalError

from tests.census.ad_common_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def build_archive(case, patch):
    from apps.data_export.runner import ExportDeadlineExceeded, build_archive as build
    from tests.data_export.test_runner import job_for, space, user
    deadline = case.bounds[1]
    for at, completes in ((deadline - timedelta(seconds=300), True), (deadline, False), (deadline + EDGE, False)):
        suffix = uuid4().hex[:10]
        job = job_for(space("r32d-export-" + suffix), user("r32d-exporter-" + suffix))
        type(job).objects.filter(pk=job.pk).update(deadline_at=deadline)
        job.refresh_from_db()
        freeze(patch, at)
        if completes:
            path, manifest, tempdir = build(job, page_size=2, monotonic=lambda: 0.0)
            try:
                assert manifest["deadline"]["outcome"] == "completed" and zipfile.is_zipfile(path), (case.name, at)
            finally:
                tempdir.cleanup()
        else:
            with pytest.raises(ExportDeadlineExceeded):
                build(job, page_size=2, monotonic=lambda: 0.0)


def subject_archive(case, patch):
    from apps.data_export.runner import ExportDeadlineExceeded
    from apps.data_export.subject_archive import build_subject_archive
    from apps.data_export.subject_services import create_subject_export
    from apps.makerspaces.models import Makerspace
    from tests.accounts.account_factories import make_membership
    from tests.accounts.ua1_helpers import person
    deadline = case.bounds[1]
    for at, completes in ((deadline - timedelta(seconds=300), True), (deadline, False), (deadline + EDGE, False)):
        suffix = uuid4().hex[:10]
        space = Makerspace.objects.create(name="Subject " + suffix, slug="r32d-subject-" + suffix, enabled_modules=["membership", "member_accounts"], enabled_features=["membership.self_export"])
        owner = person("r32d-subject-" + suffix)
        make_membership(owner, space)
        freeze(patch, at - timedelta(minutes=5))
        job = create_subject_export(owner, space)
        type(job).objects.filter(pk=job.pk).update(deadline_at=deadline)
        job.refresh_from_db()
        freeze(patch, at)
        if completes:
            path, manifest, tempdir = build_subject_archive(job, monotonic=lambda: 0.0)
            try:
                assert manifest["snapshot_at"] == at.isoformat() and zipfile.is_zipfile(path), (case.name, at)
            finally:
                tempdir.cleanup()
        else:
            with pytest.raises((ExportDeadlineExceeded, OperationalError)):  # remaining 0 also arms a 1 ms statement_timeout that may fire first
                build_subject_archive(job, monotonic=lambda: 0.0)


def export_task(case, patch):
    from django.utils import timezone
    from apps.data_export import tasks
    clock, seen = [], []
    patch.setattr(timezone, "now", lambda: clock.append(1) or case.now)
    patch.setattr(tasks, "run_export_job", lambda job_id: seen.append(job_id))
    assert tasks.run_data_export_task.run(41) is None and seen == [41] and clock == [], case.name


_D = "data_export."
CASES = {
    key(_D + "runner", "build_archive"): build_archive,
    key(_D + "subject_archive", "build_subject_archive"): subject_archive,
    key(_D + "tasks", "run_data_export_task"): export_task,
}
TRANSACTIONAL_CASES = {key(_D + "runner", "build_archive"), key(_D + "subject_archive", "build_subject_archive")}

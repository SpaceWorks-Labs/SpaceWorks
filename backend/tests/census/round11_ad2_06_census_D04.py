"""Round 11, lane ``ad2``, shard 6: admin_api bulk-import jobs and data_export subject exports.

A bulk-import job is stamped ``completed_at`` with the frozen instant (never a derived local day), and a personal
export is downloadable strictly BEFORE its retention instant, with a download TTL that is ELAPSED seconds capped by
the time that is left. The one-export-per-day throttle is a 24-ELAPSED-hour window, so the day on which the clocks
change (23 or 25 local hours) does not move it. Authority, module gates and storage are stubbed at their seams
because the clock is the subject. Expected values are literals. All entries are ``DATABASE_CASES``.
"""
from datetime import timedelta
from uuid import uuid4

from django.conf import settings

from tests.census.round11_ad2_world_census_D04 import DAY, EDGE, edges, freeze, register, seed_world, stamp


def import_job(world, status="pending"):
    from apps.admin_api.models import BulkImportJob

    return BulkImportJob.objects.create(makerspace=world.space, actor=world.actor, mode=BulkImportJob.Mode.PREVIEW,
                                        status=status)


def job_complete(case, patch):
    from apps.admin_api.models import BulkImportJob

    world = seed_world(case.now)
    for at in edges(case):
        job = import_job(world, "running")
        freeze(patch, at)
        result = {"created": 2, "summary": {"update": 3, "errors": 1, "warnings": 0}}
        yield (job.pk, result, 6), {}, None, None
        stored = BulkImportJob.objects.get(pk=job.pk)
        assert (stored.status, stored.completed_at) == ("completed", at), at
        assert (stored.created_count, stored.updated_count, stored.error_count, stored.warning_count,
                stored.processed_rows) == (2, 3, 1, 0, 6), at


def job_claim(case, patch):
    from apps.admin_api.models import BulkImportJob
    from apps.makerspaces import platform
    from apps.operations.cloud_jobs import authority

    world, end = seed_world(case.now), case.bounds[1]
    refused = import_job(world)
    freeze(patch, end - EDGE)
    patch.setattr(authority, "allowed", lambda *args, **kwargs: False)
    yield (refused.pk,), {}, None, None  # authority withdrawn after the upload: fails closed at the frozen instant
    stored = BulkImportJob.objects.get(pk=refused.pk)
    assert (stored.status, stored.completed_at, stored.error) == ("failed", end - EDGE, "Requester authority changed.")
    switched_off = import_job(world)
    freeze(patch, end)
    patch.setattr(authority, "allowed", lambda *args, **kwargs: True)
    patch.setattr(platform, "module_enabled", lambda *args, **kwargs: False)
    yield (switched_off.pk,), {}, None, None
    stored = BulkImportJob.objects.get(pk=switched_off.pk)
    assert (stored.status, stored.completed_at, stored.error) == ("failed", end, "Bulk import is switched off.")
    runnable = import_job(world)
    patch.setattr(platform, "module_enabled", lambda *args, **kwargs: True)
    yield (runnable.pk,), {}, ("running", None), lambda job: (job.status, job.completed_at)
    yield (runnable.pk,), {}, None, None  # a job already running is never claimed twice


def subject_job(world, expires_at, **columns):
    from apps.data_export.models import DataExportJob
    from apps.data_export.subject_services import SUBJECT_FIDELITY

    return DataExportJob.objects.create(makerspace=world.space, requested_by=world.actor, fidelity=SUBJECT_FIDELITY,
                                        status=columns.pop("status", DataExportJob.Status.AVAILABLE),
                                        object_key="census/" + uuid4().hex, expires_at=expires_at, **columns)


def stub_subject_gates(patch):
    from apps.data_export import subject_services
    from apps.makerspaces.models import Makerspace

    patch.setattr(subject_services, "require_feature_locked",
                  lambda space, key: space if hasattr(space, "pk") else Makerspace.objects.get(pk=space))
    patch.setattr(subject_services, "require_module", lambda *args, **kwargs: None)
    # The census actor holds no member row; the membership check is a gate here, not the time rule under proof.
    patch.setattr(subject_services, "active_membership", lambda user, makerspace_id: object())
    patch.setattr(subject_services.limits, "check_quota", lambda *args, **kwargs: None)
    return subject_services


def subject_download(case, patch):
    from rest_framework.exceptions import ValidationError

    services = stub_subject_gates(patch)
    patch.setattr(services.storage, "signed_archive_url", lambda key, ttl: f"signed:{ttl}")
    world, end = seed_world(case.now), case.bounds[1]
    short = subject_job(world, end)
    pick = lambda out: (out["url"], out["expires_at"])  # noqa: E731
    for at, live in zip(edges(case), (True, False, False), strict=True):  # strictly before retention
        freeze(patch, at)
        # The TTL is capped to the time left (at least 1 s), so the link never outlives the export.
        yield (short, world.actor), {}, (("signed:1", at + timedelta(seconds=1)) if live else ValidationError), pick
    long = subject_job(world, end + 30 * DAY)
    freeze(patch, end)
    ttl = settings.DATA_EXPORT_DOWNLOAD_TTL_SECONDS
    yield (long, world.actor), {}, (f"signed:{ttl}", end + timedelta(seconds=ttl)), pick
    pending = subject_job(world, end + DAY, status="pending")
    yield (pending, world.actor), {}, ValidationError, None  # only an AVAILABLE export has a file to download


def subject_create(case, patch):
    from rest_framework.exceptions import Throttled

    services = stub_subject_gates(patch)
    world, start = seed_world(case.now), case.bounds[0]
    earlier = subject_job(world, start + 30 * DAY)
    stamp(earlier, created_at=start)
    freeze(patch, start + DAY - EDGE)  # 24 ELAPSED hours not yet over: throttled (23/25 local hours never matter)
    yield (world.actor, world.space), {}, Throttled, None
    freeze(patch, start + DAY)
    yield (world.actor, world.space), {}, start + DAY + timedelta(seconds=settings.DATA_EXPORT_RETENTION_SECONDS), \
        lambda job: job.expires_at
    assert services.DataExportJob.objects.filter(requested_by=world.actor).count() == 2


TABLE = (
    ("admin_api.tasks", "_complete_job", job_complete),
    ("admin_api.tasks", "_claim_job", job_claim),
    ("data_export.subject_services", "signed_download", subject_download),
    ("data_export.subject_services", "create_subject_export", subject_create),
)
CASES = register(TABLE)
DATABASE_CASES = set(CASES)

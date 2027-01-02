"""Round 11 lane qz (decision 760), shape "import-job / object lease instants".

A tenant-import job's ``expires_at``, a sweep lease's ``last_run_at`` and an object's ``claimed_at`` are absolute
instants. Contract (the comparisons in the code): a job is gone AT ``expires_at`` (``<= now``); a named lease or
a promotion claim is stale once a full duration has elapsed (``now - last >= duration``, claim ``<= now - 15m``);
a candidate must be strictly older than its grace (``updated_at < now - 2m``); a live promotion claim is
``claimed_at > now - 15m``. The witnesses store each instant at the scenario's New York day end (a different
instant from the UTC midnight in all five scenarios), reset the row before every probe and compare with
hand-written outcomes. Stamp witnesses assert the stored value equals the frozen instant exactly.
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from django.http import Http404

from tests.census.adapters.d04_probes import Entry, register
from tests.census.adapters.d04_world import seed_world

OK, NO = "ok", "refused"
LEASE15, GRACE2 = timedelta(minutes=15), timedelta(minutes=2)


def job_model():
    from apps.tenant_migration.models_import_job import TenantImportJob
    return TenantImportJob


def object_model():
    from apps.tenant_migration.models_import_objects import TenantImportObject
    return TenantImportObject


def make_job(case, **values):
    expires_at = values.pop("expires_at", case.bounds[1])
    return job_model().objects.create(source_archive_digest="d" * 64, expires_at=expires_at, **values)


def make_object(job, claimed_at):
    return object_model().objects.create(job=job, bucket_kind="private", source_key="k", staging_key="s",
                                         target_key="t", size=1, sha256="a" * 64, claimed_at=claimed_at)


def forget_leases(ctx=None):
    from apps.operations.models import PeriodicTaskRun
    PeriodicTaskRun.objects.filter(name__startswith="tenant-import-").delete()


def prepare_job(**values):
    def build(case):
        return NS(case=case, start=case.bounds[0], end=case.bounds[1], job=make_job(case, **values))
    return build


def reset_job(ctx):
    forget_leases()
    job_model().objects.filter(pk=ctx.job.pk).update(expires_at=ctx.end)


# --- expiry shape: a job is gone AT expires_at ---------------------------------------------------------------
def call_with_job_id(invoke, ctx, at):
    return invoke(ctx.job.pk)


def cleanup_expired(invoke, ctx, at):
    if not job_model().objects.filter(pk=ctx.job.pk).exists():
        ctx.job = make_job(ctx.case, id=ctx.job.pk)
    return invoke(now=at)


def finish_expired(invoke, ctx, at):
    return cleanup_expired(lambda now: invoke(ctx.job.pk, now), ctx, at)


def cleanup_after(ctx, at, outcome, value):
    assert job_model().objects.filter(pk=ctx.job.pk).exists() is (outcome == NO), at


def staging_fence(invoke, ctx, at):
    from apps.operations.models import PeriodicTaskRun
    from apps.tenant_migration.services_import_staging import staging_lease_name
    token = ctx.end - timedelta(hours=1)
    PeriodicTaskRun.objects.create(name=staging_lease_name(ctx.job.pk), last_run_at=token)
    with invoke(ctx.job.pk, token) as held:
        return NO if held is None else held


def named_lease(invoke, ctx, at):
    from apps.operations.models import PeriodicTaskRun
    name = "tenant-import-census-lease"
    PeriodicTaskRun.objects.create(name=name, last_run_at=ctx.end - LEASE15)
    return invoke(name, at)


# --- sweep shape: candidates selected by a window; the dispatch itself is stubbed --------------------------
def sweep_call(invoke, ctx, at):
    from apps.tenant_migration import import_job_cleanup as module
    ctx.patch.setattr(module, "dispatch", lambda *args, **kwargs: None)
    return invoke(now=at)


def stale_pending(case):
    start, end = case.bounds
    job = make_job(case, expires_at=end, actor=seed_world(case.now).actor)
    job_model().objects.filter(pk=job.pk).update(created_at=start)
    return NS(case=case, start=start, end=end, job=job)


def finalizing(case):
    job = make_job(case, status="finalizing", actor=seed_world(case.now).actor)
    return NS(case=case, end=case.bounds[1], job=job, obj=make_object(job, case.bounds[1] - LEASE15))


def materializing(case):
    actor = seed_world(case.now).actor
    job = make_job(case, status="materializing", actor=actor, run_request={"actor_id": actor.pk})
    return NS(case=case, end=case.bounds[1], job=job)


def reset_updated(ctx):
    forget_leases()
    job_model().objects.filter(pk=ctx.job.pk).update(updated_at=ctx.end - GRACE2)


# --- object-claim shape --------------------------------------------------------------------------------------
def object_row(case):
    end = case.bounds[1]
    job = make_job(case)
    return NS(case=case, end=end, job=job, row=make_object(job, end - LEASE15))


def reset_object(ctx):
    object_model().objects.filter(pk=ctx.row.pk).update(state="staged", claimed_at=ctx.end - LEASE15)


def claim_object(invoke, ctx, at):
    return invoke(ctx.row)


def claim_object_after(ctx, at, outcome, value):
    if outcome == OK:
        assert value == at and object_model().objects.get(pk=ctx.row.pk).claimed_at == at


def renew_once(invoke, ctx, at):
    from apps.tenant_migration.promotion_lease import PromotionClaimHeartbeat
    return invoke(PromotionClaimHeartbeat(ctx.row.pk, ctx.end - LEASE15, lease_duration=LEASE15))


def renew_after(ctx, at, outcome, value):
    assert value is True and object_model().objects.get(pk=ctx.row.pk).claimed_at == at


# --- terminal stamp shape ------------------------------------------------------------------------------------
def refuse_requester(case):
    attempt = uuid4()
    job = make_job(case, status="materializing", run_attempt=attempt)
    return NS(case=case, end=case.bounds[1], job=job, actor=seed_world(case.now).actor, attempt=attempt)


def reset_materializing(ctx):
    job_model().objects.filter(pk=ctx.job.pk).update(status="materializing", terminal_at=None, failure_code="")


def refuse_call(invoke, ctx, at):
    return invoke(ctx.job.pk, ctx.actor, ctx.attempt)


def refuse_after(ctx, at, outcome, value):
    assert value.terminal_at == at and value.status == "failed", at


def reset_scrub(ctx):
    job_model().objects.filter(pk=ctx.job.pk).update(scrubbed_at=None, status="completed")


def scrub_call(invoke, ctx, at):
    return invoke(ctx.job)


def scrub_after(ctx, at, outcome, value):
    assert value.scrubbed_at == at, at


def table():
    from apps.tenant_migration.insertion_errors import ImportPromotionInProgress

    live_then_dead, dead_then_live = (OK, NO, NO), (NO, OK, OK)
    pending, always = prepare_job(status="pending"), (OK, OK, OK)
    return (
        Entry("tenant_migration.services_import_upload", "_locked_job", prepare_job(), reset_job,
              call_with_job_id, live_then_dead, (Http404,)),
        Entry("tenant_migration.services_import_staging", "_claim_staging_lease", pending, reset_job,
              call_with_job_id, live_then_dead, (), refused_value=None),
        Entry("tenant_migration.import_job_cleanup", "cleanup_expired_import_jobs", prepare_job(), reset_job,
              cleanup_expired, dead_then_live, (), refused_value=0, after=cleanup_after),
        Entry("tenant_migration.import_job_cleanup", "_finish_expired_job", prepare_job(), reset_job,
              finish_expired, dead_then_live, (), refused_value=0, after=cleanup_after),
        Entry("tenant_migration.services_import_staging", "_staging_fence", pending, reset_job, staging_fence,
              live_then_dead, (), refused_value=NO),
        Entry("tenant_migration.import_job_cleanup", "_claim_named_cleanup_lease", prepare_job(), reset_job,
              named_lease, dead_then_live, (), refused_value=False),
        Entry("tenant_migration.object_promotion", "_claim_staged_object", object_row, reset_object, claim_object,
              dead_then_live, (ImportPromotionInProgress,), after=claim_object_after),
        Entry("tenant_migration.promotion_lease", "PromotionClaimHeartbeat._renew_once", object_row, reset_object,
              renew_once, always, (), after=renew_after),
        Entry("tenant_migration.services_import_run", "_refuse_requester", refuse_requester, reset_materializing,
              refuse_call, always, (), after=refuse_after),
        Entry("tenant_migration.services_import_job", "scrub_terminal_job", prepare_job(status="completed"),
              reset_scrub, scrub_call, always, (), after=scrub_after),
        Entry("tenant_migration.import_job_cleanup", "resume_stale_pending_import_jobs", stale_pending,
              lambda ctx: forget_leases(), sweep_call, live_then_dead, (), refused_value=0),
        Entry("tenant_migration.import_job_cleanup", "resume_expired_finalizing_import_jobs", finalizing,
              lambda ctx: forget_leases(), sweep_call, dead_then_live, (), refused_value=0),
        Entry("tenant_migration.import_job_cleanup", "resume_stalled_materializations", materializing,
              reset_updated, sweep_call, (NO, NO, OK), (), refused_value=0),
    )


CASES, DATABASE_CASES = register(table())

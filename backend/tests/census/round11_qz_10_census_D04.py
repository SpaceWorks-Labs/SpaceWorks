"""Round 11 lane qz (decision 760, round 3), shape "tenant-migration stored instants and failure stamps".

Every row here records the exact clock instant (updated_at, terminal_at, quota_charged_at) or a deadline equal to
now plus an ELAPSED duration (24 hours, a configured number of seconds), never a day, or (prepare_import_handle)
refuses a claim while a retired reservation is live strictly before its expires_at. The clock is frozen at
end - 1us, end and end + 1us of the scenario's New York day (none equals the UTC midnight); stored values are
compared with the frozen literal. Storage, hooks and mail are stubbed.
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from django.conf import settings

from tests.census.adapters.d04_probes import Entry, register
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_qz_05_census_D04 import job_model, make_job, make_object, object_model
from tests.census.round11_qz_08_census_D04 import superadmin

OK, NO, ALWAYS = "ok", "refused", ("ok", "ok", "ok")


def capture_model():
    from apps.tenant_migration.models import TenantDumpCapture
    return TenantDumpCapture


def capture_ctx(status):
    def build(case):
        world = seed_world(case.now)
        row = capture_model().objects.create(requested_by=world.actor, makerspace=world.space, status=status,
                                             source_makerspace_id=world.space.pk, source_makerspace_slug="census",
                                             source_encryption_mode=False, catalog_digest="c" * 64,
                                             unpublished_object_key="census/key")
        return NS(case=case, end=case.bounds[1], world=world, row=row, status=status)
    return build


def reset_capture(ctx):
    capture_model().objects.filter(pk=ctx.row.pk).update(status=ctx.status, unpublished_object_key="census/key",
                                                         refusal_code="", refusal_detail="")


def stub_storage(ctx):
    from apps.backup import storage
    from apps.tenant_migration import tenant_dump_publication as publication
    ctx.patch.setattr(storage, "delete_archive", lambda key: True)
    ctx.patch.setattr(publication, "_delete_capture_staging", lambda capture_id: None)


def fresh(ctx):
    return capture_model().objects.get(pk=ctx.row.pk)


def fail_capture(invoke, ctx, at):
    return invoke(ctx.row.pk, RuntimeError("census failure"))


def fail_capture_after(ctx, at, outcome, value):
    row = fresh(ctx)
    assert (row.status, row.refusal_code, row.updated_at) == ("failed", "capture_failed", at), at


def fail_derivation_after(ctx, at, outcome, value):
    row = fresh(ctx)
    assert (row.status, row.refusal_code, row.updated_at) == ("failed", "derivation_failed", at), at


def delete_unpublished(invoke, ctx, at):
    stub_storage(ctx)
    return invoke("census/key", ctx.row.pk)


def cleanup_refused(invoke, ctx, at):
    stub_storage(ctx)
    return invoke()


def unpublished_after(ctx, at, outcome, value):
    row = fresh(ctx)
    assert (row.unpublished_object_key, row.updated_at) == ("", at), at


# --- import job failure / completion stamps -------------------------------------------------------------------
def job_ctx(status):
    def build(case):
        world = seed_world(case.now)
        job = make_job(case, status=status, actor=world.actor)
        return NS(case=case, end=case.bounds[1], world=world, job=job, status=status)
    return build


def reset_job_status(ctx):
    job_model().objects.filter(pk=ctx.job.pk).update(status=ctx.status, terminal_at=None, failure_code="")


def failure_after(ctx, at, outcome, value):
    job = job_model().objects.get(pk=ctx.job.pk)
    assert (job.status, job.terminal_at) == ("failed", at), at


def handle_failure(invoke, ctx, at):
    return invoke(job=ctx.job, target=None, error=RuntimeError("census"))


def record_failure(invoke, ctx, at):
    from apps.integrations import operation_failure_hooks as hooks
    ctx.patch.setattr(hooks, "tenant_import", lambda job: None)
    return invoke(ctx.job, RuntimeError("census"), attempt=None)


def commit_completion(invoke, ctx, at):
    from apps.integrations import operation_failure_hooks as hooks
    from apps.tenant_migration import event_asset_import
    ctx.patch.setattr(hooks, "tenant_import", lambda job: None)
    ctx.patch.setattr(event_asset_import, "publish_portable", lambda job: None)
    job_model().objects.filter(pk=ctx.job.pk).update(
        materialization_report={"imported": [], "identities_linked": 0, "identities_created": 0})
    return invoke(ctx.job.pk, actor=ctx.world.actor)


def completion_after(ctx, at, outcome, value):
    job = job_model().objects.get(pk=ctx.job.pk)
    assert (job.status, job.terminal_at) == ("completed", at), at


def rollback_ctx(case):
    ctx = job_ctx("failed")(case)
    ctx.row = make_object(ctx.job, None)
    return ctx


def reset_rollback(ctx):
    object_model().objects.filter(pk=ctx.row.pk).update(state="staged", claimed_at=None)


def rollback(invoke, ctx, at):
    from apps.tenant_migration import object_import
    ctx.patch.setattr(object_import.object_storage, "delete_object", lambda *args, **kwargs: None)
    return invoke(job_model().objects.get(pk=ctx.job.pk))


def rollback_after(ctx, at, outcome, value):
    row = object_model().objects.get(pk=ctx.row.pk)
    assert (value, row.state, row.updated_at) == (1, "rolled_back", at), at


def promoted_ctx(case):
    ctx = job_ctx("failed")(case)
    job_model().objects.filter(pk=ctx.job.pk).update(target_makerspace=ctx.world.space)
    ctx.row = make_object(ctx.job, case.bounds[1] - timedelta(minutes=1))
    return ctx


def reset_promoted(ctx):
    object_model().objects.filter(pk=ctx.row.pk).update(state="promoted", quota_charged_at=None,
                                                        claimed_at=ctx.end - timedelta(minutes=1))


def verify_promoted(invoke, ctx, at):
    from apps.tenant_migration import object_promotion
    ctx.patch.setattr(object_promotion.object_storage, "digest_object", lambda kind, key: (1, "a" * 64))
    return invoke(object_model().objects.get(pk=ctx.row.pk))


def verify_after(ctx, at, outcome, value):
    row = object_model().objects.get(pk=ctx.row.pk)
    assert (row.state, row.updated_at) == ("verified", at), at


def reset_staged(ctx):
    object_model().objects.filter(pk=ctx.row.pk).update(state="staged", quota_charged_at=None,
                                                        claimed_at=ctx.end - timedelta(minutes=1))


def charge(invoke, ctx, at):
    from apps.tenant_migration import event_asset_import
    ctx.patch.setattr(event_asset_import, "charge_bytes", lambda *args, **kwargs: None)
    return invoke(ctx.row.pk, ctx.world.space, claimed_at=ctx.end - timedelta(minutes=1))


def charge_after(ctx, at, outcome, value):
    row = object_model().objects.get(pk=ctx.row.pk)
    assert (row.state, row.quota_charged_at, row.updated_at) == ("promoted", at, at), at


# --- TTL stored at creation -------------------------------------------------------------------------------------
def portable_job(invoke, ctx, at):
    return invoke(ctx.world.space, None)


def portable_after(ctx, at, outcome, value):
    assert value.deadline_at == at + timedelta(seconds=settings.DATA_EXPORT_DEADLINE_SECONDS), at


def start_cloud_upload(invoke, ctx, at):
    return invoke(superadmin(), "d" * 64, 10)


def cloud_after(ctx, at, outcome, value):
    assert value.expires_at == at + timedelta(hours=24), at  # 24 elapsed hours, also across a DST day


def handle_ctx(case):
    from apps.makerspaces.models_profiles import PublicHandleRedirect
    world = seed_world(case.now)
    PublicHandleRedirect.objects.create(user=world.actor, handle="census-old-" + uuid4().hex[:6],
                                        released_at=case.bounds[0], expires_at=case.bounds[1])
    return NS(case=case, end=case.bounds[1], world=world)


def claim_handle(invoke, ctx, at):
    return invoke({"handle": "census-new-" + uuid4().hex[:6], "user_id": ctx.world.actor.pk})


def keep(ctx):
    """Nothing to reset: the row is only read."""


def table():
    return (
        Entry("tenant_migration.tenant_dump_capture", "_fail_capture", capture_ctx("capturing"), reset_capture,
              fail_capture, ALWAYS, (), after=fail_capture_after),
        Entry("tenant_migration.tenant_dump_derivation", "_fail_derivation", capture_ctx("deriving"), reset_capture,
              fail_capture, ALWAYS, (), after=fail_derivation_after),
        Entry("tenant_migration.tenant_dump_publication", "_delete_unpublished", capture_ctx("refused"),
              reset_capture, delete_unpublished, ALWAYS, (), after=unpublished_after),
        Entry("tenant_migration.tenant_dump_cleanup", "cleanup_refused_tenant_dump_artifacts",
              capture_ctx("refused"), reset_capture, cleanup_refused, ALWAYS, (), after=unpublished_after),
        Entry("tenant_migration.materialization_failure", "handle_materialization_failure",
              job_ctx("materializing"), reset_job_status, handle_failure, ALWAYS, (), after=failure_after),
        Entry("tenant_migration.services_import_run", "_record_failure", job_ctx("materializing"),
              reset_job_status, record_failure, ALWAYS, (), after=failure_after),
        Entry("tenant_migration.import_finalization", "_commit_completion", job_ctx("finalizing"),
              reset_job_status, commit_completion, ALWAYS, (), after=completion_after),
        Entry("tenant_migration.object_import", "rollback_import_objects", rollback_ctx, reset_rollback, rollback,
              ALWAYS, (), after=rollback_after),
        Entry("tenant_migration.object_promotion", "_verify_promoted_object", promoted_ctx, reset_promoted,
              verify_promoted, ALWAYS, (), after=verify_after),
        Entry("tenant_migration.object_promotion", "_mark_promoted_and_charge", promoted_ctx, reset_staged, charge,
              ALWAYS, (), after=charge_after),
        Entry("tenant_migration.archive_envelope", "_portable_job", job_ctx("pending"), keep, portable_job,
              ALWAYS, (), after=portable_after),
        Entry("tenant_migration.cloud_import_upload", "start", job_ctx("pending"), keep, start_cloud_upload,
              ALWAYS, (), after=cloud_after),
        Entry("tenant_migration.catalog_profiles", "prepare_import_handle", handle_ctx, keep, claim_handle,
              (NO, OK, OK), (), refused_value=False),
    )


CASES, DATABASE_CASES = register(table())

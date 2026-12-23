"""Round 11 lane qz (decision 760), shape "stored instant": a function records ``now`` or ``now + duration``.

Contract: the stored value is the exact clock instant (never rounded to a UTC or local day) and a TTL is an
ELAPSED duration added to it (24 hours or a configured number of seconds), so across the spring and fall DST
days the stored expiry is still ``at + 24h`` and not the next local midnight. Each witness freezes the clock
at ``end - 1us``, ``end`` and ``end + 1us`` of the scenario's New York day (none equals the UTC midnight),
resets the row, calls the real function and compares the stored column with a hand-written literal.
"""
from datetime import timedelta
from tempfile import NamedTemporaryFile
from types import SimpleNamespace as NS

from django.conf import settings
from django.http import Http404

from tests.census.adapters.d04_probes import Entry, register
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_qz_04_census_D04 import prepare as gate_prepare, reset as gate_reset, row as gate_row
from tests.census.round11_qz_05_census_D04 import job_model, make_job

OK, NO, ALWAYS = "ok", "refused", ("ok", "ok", "ok")


# --- upload session TTLs -------------------------------------------------------------------------------------
def upload_job(case):
    handle = NamedTemporaryFile(delete=False, suffix=".tar.age")
    handle.close()
    job = make_job(case, status="uploading", upload_total_bytes=4, archive_path=handle.name)
    return NS(case=case, end=case.bounds[1], job=job, path=handle.name, actor=seed_world(case.now).actor)


def reset_upload(ctx):
    open(ctx.path, "wb").close()
    job_model().objects.filter(pk=ctx.job.pk).update(status="uploading", upload_received_bytes=0, expires_at=ctx.end)


def receive_chunk(invoke, ctx, at):
    return invoke(ctx.actor, ctx.job.pk, 0, b"abcd")


def receive_after(ctx, at, outcome, value):
    if outcome != OK:  # a job whose idle window has ended is gone (404), nothing is stored
        return
    assert value.expires_at == at + timedelta(hours=24), at  # idle window: 24 elapsed hours, not a local day
    assert value.upload_received_bytes == 4


def reset_complete(ctx):
    job_model().objects.filter(pk=ctx.job.pk).update(status="uploading", upload_received_bytes=4, expires_at=ctx.end)


def complete_upload(invoke, ctx, at):
    return invoke(ctx.actor, ctx.job.pk, None)


def complete_after(ctx, at, outcome, value):
    if outcome != OK:
        return
    assert value.status == "pending"
    assert value.expires_at == at + timedelta(seconds=settings.DATA_EXPORT_RETENTION_SECONDS), at


# --- gate reopen stamps ----------------------------------------------------------------------------------------
def open_gate(invoke, ctx, at):
    return invoke(gate_row(ctx), ctx.world.actor, action="tenant_migration.source_gate_recovered")


def open_after(ctx, at, outcome, value):
    gate = gate_row(ctx)
    assert gate.reopened_at == at and gate.state == "open" and gate.lease_expires_at is None, at
    assert gate.fencing_token == 2  # reopening fences the previous owner


def copy_capture_ctx(case):
    ctx = gate_prepare("quiesced")(case)
    from apps.tenant_migration.models_source_gate import SourceMigrationGate
    SourceMigrationGate.objects.filter(pk=ctx.space.pk).update(lease_expires_at=ctx.end + timedelta(days=1))
    return ctx


def reset_copy_capture(ctx):
    gate_reset(ctx)
    type(gate_row(ctx)).objects.filter(pk=ctx.space.pk).update(
        purpose="copy_capture", lease_expires_at=ctx.end + timedelta(days=1))


def release_capture(invoke, ctx, at):
    from apps.tenant_migration.source_gate import GateLease
    return invoke(GateLease(ctx.space.pk, ctx.owner, 1, "quiesced", ctx.end, "copy_capture"))


def release_after(ctx, at, outcome, value):
    gate = gate_row(ctx)
    assert gate.reopened_at == at and gate.state == "open" and value == 2, at


# --- self-host move export stamp ---------------------------------------------------------------------------------
def move_ctx(case):
    from apps.tenant_migration.models_selfhost_move import SelfHostMoveRequest
    world = seed_world(case.now)
    move = SelfHostMoveRequest.objects.create(makerspace=world.space, status="exporting")  # _finish records an export run
    return NS(case=case, end=case.bounds[1], world=world, move=move)


def reset_move(ctx):
    type(ctx.move).objects.filter(pk=ctx.move.pk).update(status="exporting", exported_at=None, failure_code="")


def finish_move(invoke, ctx, at):
    from apps.tenant_migration import selfhost_move_notifications as notices
    ctx.patch.setattr(notices, "notify_status", lambda move: None)
    return invoke(ctx.move.pk, ctx.world.actor, path="p", digest="d" * 64)


def finish_after(ctx, at, outcome, value):
    assert value.exported_at == at and value.status == "exported", at


def table():
    return (
        Entry("tenant_migration.services_import_upload", "_receive_local_chunk", upload_job, reset_upload,
              receive_chunk, (OK, NO, NO), (Http404,), after=receive_after),
        Entry("tenant_migration.services_import_upload", "_complete_locked", upload_job, reset_complete,
              complete_upload, (OK, NO, NO), (Http404,), after=complete_after),
        Entry("tenant_migration.source_gate", "_open", gate_prepare("quiesced"), gate_reset, open_gate, ALWAYS, (),
              after=open_after),
        Entry("tenant_migration.source_gate_release", "release_after_copy_capture", copy_capture_ctx,
              reset_copy_capture, release_capture, ALWAYS, (), after=release_after),
        Entry("tenant_migration.selfhost_move", "_finish", move_ctx, reset_move, finish_move, ALWAYS, (),
              after=finish_after),
    )


CASES, DATABASE_CASES = register(table())

"""Round 16 shard 14 (decisions 760, 898): the events asset worker lease and the staged-form file cleanup receipt (persisted custody rows).

* ``submissions.asset_jobs.AssetJob.edit``  the worker lease is a strict fence: acquiring needs the lease free (``lease_until`` unset or ``<= now``), renewing needs it still held by THIS worker
  (``lease_until > now``); every successful edit leases ``now + 5 min``
* ``staged_forms.retention._cleanup_receipt``  a receipt is cleaned only when ``not_before <= now``, ``next_attempt_at <= now`` and its lease is free or ``lease_until <= now``; a clean run stamps
  ``last_deleted_at = now`` and retries ``now + 6 h``
"""
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import freeze, liveness, make, tenants
from tests.census.scenarios_census_D04 import EDGE, key

HOUR, DAY = timedelta(hours=1), timedelta(days=1)


def _lease_world(tenant, lease_until, lease_token):
    from apps.events.models import Event
    from apps.events.submissions.models_assets import HackathonParticipantAsset, SubmissionAssetWork
    event = fill(Event, tenant.ctx, makerspace=tenant.space, status="published", starts_at=lease_until + 400 * DAY,
                 ends_at=lease_until + 401 * DAY)
    asset = fill(HackathonParticipantAsset, tenant.ctx, event=event, member=tenant.member, kind="resume", extension="pdf", subtype="pdf",
                 declared_bytes=1, effective_cap=1, reserved_bytes=1, state="aborted")
    work = fill(SubmissionAssetWork, tenant.ctx, participant_asset=asset, state="pending", lease_until=lease_until, lease_token=lease_token)
    return event, asset, work


def edit(invoke, case, patch):
    from apps.events.submissions import asset_jobs
    from apps.events.submissions.errors import SubmissionError
    end = case.bounds[1]
    tenant = tenants(mk_world(case))[0]

    @contextmanager
    def locked(**kwargs):
        yield NS(event=NS(makerspace=tenant.space))
    patch.setattr(asset_jobs, "boundary", lambda: NS(locked=locked))
    probes = (end - EDGE, end, end + EDGE)
    for acquire, expected in ((True, (False, True, True)), (False, (True, False, False))):
        for at, allowed in zip(probes, expected, strict=True):
            token = uuid4()
            event, asset, work = _lease_world(tenant, end, None if acquire else token)
            job = asset_jobs.AssetJob(actor=None, event_id=event.pk, team_id=None, asset_id=asset.pk, participant=True, storage=NS())
            job.token = token
            freeze(patch, at)
            try:
                got = invoke(job, lambda a, w, c: "done", acquire=acquire) == "done"
            except SubmissionError as error:
                assert error.code == "lease_lost", (case.name, acquire, at)
                got = False
            assert got is allowed, (case.name, acquire, at)
            work.refresh_from_db()
            if allowed:
                assert work.lease_until == at + timedelta(minutes=5), (case.name, acquire, at)
            else:
                assert work.lease_until == end, (case.name, acquire, at)


def _receipt(field, **extra):
    return make("apps.events.staged_forms.upload_models.StageFileCleanup", field, bucket="census", event_id_snapshot=1,
                tenant_id=lambda t, v: t.space.pk, **extra)


def _clean(invoke, tenant, at, row):
    return invoke(row, store=NS(delete=lambda keys: None))


_CLEANUP = key("events.staged_forms.retention", "_cleanup_receipt")
_EDIT = key("events.submissions.asset_jobs", "AssetJob.edit")
CASES = {
    _EDIT: callable_case(_EDIT, edit),
    _CLEANUP: liveness(_CLEANUP, (
        (_receipt("not_before", next_attempt_at=lambda t, v: v - DAY), "due_lte", timedelta()),
        (_receipt("next_attempt_at", not_before=lambda t, v: v - DAY), "due_lte", timedelta()),
        (_receipt("lease_until", not_before=lambda t, v: v - DAY, next_attempt_at=lambda t, v: v - DAY), "due_lte", timedelta())),
        _clean, scoped=False, per_probe=True, flag=True),
}
DATABASE_CASES = set(CASES)

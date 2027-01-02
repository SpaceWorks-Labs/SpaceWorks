"""Round 17 shard 02 (decisions 760, 898): submissions sweeps over a stored instant, on fresh persisted New York tenants (``round11_r5`` ``liveness``).

* ``stage_notices.remind_due_stages``  a stage is queued while ``now < deadline`` (``deadline__gt``) and ``deadline <= now + 24 h`` (``deadline__lte``)
* ``stage_judge_reminders.remind_judges``  an open round with reminders on is queued until ``now >= closes_at``; the CLOSING phase (3) joins from ``closes_at - 24 h <= now``
* ``retention.expire_locked``  a participant asset expires when ``expires_at <= at`` and it has no ``expired_at`` (state ``expiring``)
* ``deadlines.lock_event_submissions``  a submitted project locks only when ``now > team cutoff`` (STRICT)
"""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone as dt_timezone
from types import SimpleNamespace as NS
from unittest import mock

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import liveness
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)
FAR = datetime(2031, 1, 1, tzinfo=dt_timezone.utc)
_S = "events.submissions."


def _event(tenant, value=None):
    from apps.events.models import Event
    return fill(Event, tenant.ctx, makerspace=tenant.space, status="published", starts_at=FAR, ends_at=FAR + timedelta(hours=2))


def _stage(tenant, value):
    from apps.events.judging.models_options import HackathonProgrammeOptions
    from apps.events.submissions.models_stages import SubmissionStage
    event = _event(tenant)
    fill(HackathonProgrammeOptions, tenant.ctx, event=event, stage_reminder_email=True)
    return fill(SubmissionStage, tenant.ctx, event=event, position=1, name="Census stage", deadline=value)


@contextmanager
def _hooks(tenant, notices):
    """The submission lock boundary and the judging notice outbox are recorded; spaces are all 'live'."""
    @contextmanager
    def locked(**kwargs):
        from apps.events.models import Event
        yield NS(event=Event.objects.get(pk=kwargs["event_id"]))
    from apps.makerspaces.models import Makerspace
    with (mock.patch("apps.makerspaces.scheduled_scope.live_space_ids", lambda feature, *_rest: [s.pk for s in Makerspace.objects.all()]),
          mock.patch("apps.events.submissions.ports.boundary", lambda: NS(locked=locked)),
          mock.patch("apps.events.submissions.deadlines.boundary", lambda: NS(locked=locked)),
          mock.patch("apps.events.judging.boundary.notice", lambda event, kind, source_id, revision: notices.append((kind, source_id, revision)))):
        yield


def _reminders(invoke, tenant, at, row):
    notices = []
    with _hooks(tenant, notices):
        invoke(at)
    return {source for kind, source, _ in notices if kind == "stage_deadline_reminder"}


def _round(phase):
    def build(tenant, value):
        from apps.events.judging.models_definitions import JudgingRound
        row = fill(JudgingRound, tenant.ctx, event=_event(tenant), key="r17", mode="weighted_1_5", state="open", judge_reminders=True,
                   opens_at=value - 3 * DAY, closes_at=value)
        row.phase = phase
        return row
    return build


def _judges(invoke, tenant, at, row):
    notices = []
    with _hooks(tenant, notices):
        invoke(at)
    return {source for kind, source, revision in notices if kind == "judge_reminder" and (row.phase is None or revision == row.phase)}


def _asset(tenant, value):
    from apps.events.submissions.models_assets import HackathonParticipantAsset
    return fill(HackathonParticipantAsset, tenant.ctx, event=_event(tenant), member=tenant.member, kind="resume", extension="pdf",
                subtype="pdf", declared_bytes=1, effective_cap=1, reserved_bytes=1, state="ready", expires_at=value,
                ready_at=value - DAY, actual_bytes=1, sha256="a" * 64, scan_status="clean")


def _expire(invoke, tenant, at, row):
    invoke(event=row.event, actor=None, at=at)
    row.refresh_from_db()
    return [row.pk] if row.expired_at is not None and row.state == "expiring" else []


def _submitted(tenant, value):
    from apps.events.hackathons.team_models import HackathonTeam
    from apps.events.submissions.models_projects import HackathonSubmission, SubmissionSnapshot
    event = _event(tenant)
    team = fill(HackathonTeam, tenant.ctx, event=event, name="Census team", normalized_name="census-" + str(event.pk), state="disbanded")
    row = fill(HackathonSubmission, tenant.ctx, event=event, team=team, state="submitted")
    snapshot = fill(SubmissionSnapshot, tenant.ctx, submission=row)
    HackathonSubmission.objects.filter(pk=row.pk).update(current_snapshot=snapshot)
    row.refresh_from_db()
    row.cutoff = value
    return row


def _lock(invoke, tenant, at, row):
    notices = []
    with (_hooks(tenant, notices), mock.patch("apps.events.submissions.stage_runtime.team_cutoff", lambda context: row.cutoff),
          mock.patch("apps.events.submissions.notifications.enqueue_locked", lambda **values: None)):
        return invoke(event_id=row.event_id, now=at)


def _case(module, name, checks, call, **options):
    operation = key(module, name)
    return operation, liveness(operation, checks, call, scoped=False, **options)


CASES = dict((
    _case(_S + "stage_notices", "remind_due_stages", (
        (_stage, "live_gt", timedelta()), (_stage, "due_lte", -DAY)), _reminders),
    _case(_S + "stage_judge_reminders", "remind_judges", (
        (_round(None), "live_gt", timedelta()), (_round(3), "due_lte", -DAY)), _judges),
    _case(_S + "retention", "expire_locked", ((_asset, "due_lte", timedelta()),), _expire),
    _case(_S + "deadlines", "lock_event_submissions", ((_submitted, "due_lt", timedelta()),), _lock, per_probe=True, flag=True,
          expect=lambda row: row.pk),
))
DATABASE_CASES = set(CASES)

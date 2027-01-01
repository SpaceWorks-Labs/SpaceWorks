"""Round 16 shard 03 (decisions 760, 898): events sweeps over a stored instant, built with the ``round11_r5`` liveness table.

Every row is a fresh persisted tenant; the stored instant sits at the scenario day's END and the clock at ``end - 1us``, ``end``, ``end + 1us``. Membership of THIS row in the real function's
selection is the verdict (the rows of a second tenant must stay out where the function is tenant-scoped).

* ``submissions.cleanup_schedule.due_work_ids``  asset work is selected when ``next_attempt_at <= now`` and its lease is free or ``lease_until <= now`` (a settled-upload asset)
* ``certificates.print_cleanup.cleanup_expired``  a badge print job is cleaned when ``next_cleanup_at`` is unset / ``<= now`` AND (``expires_at <= now`` OR it is cancelled)
* ``tasks_assets.sweep_asset_deadlines_task``  a hackathon config is locked when ``submission_deadline <= now``
* ``staged_forms.rsvp_reminders.discover``  an offered application is discovered while ``now < rsvp_due_at <= now + 1 day`` (the reminder window)
"""
from datetime import datetime, timedelta, timezone as dt_timezone
from unittest import mock
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import liveness, make
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)
FAR = datetime(2031, 1, 1, tzinfo=dt_timezone.utc)


def _event(tenant, value=None):
    from apps.events.models import Event
    return fill(Event, tenant.ctx, makerspace=tenant.space, status="published", starts_at=FAR, ends_at=FAR + timedelta(hours=2))


def _asset(tenant, value):
    from apps.events.submissions.models_assets import HackathonParticipantAsset
    return fill(HackathonParticipantAsset, tenant.ctx, event=_event(tenant), member=tenant.member, kind="resume", extension="pdf",
                subtype="pdf", declared_bytes=1, effective_cap=1, reserved_bytes=1, state="aborted")


def _job(field, **fixed):
    def build(tenant, value):
        from apps.events.certificates.print_models import BadgePrintJob, EventBadgeTemplateRevision
        event = _event(tenant)
        revision = fill(EventBadgeTemplateRevision, tenant.ctx, event=event, document={}, stock="a4")
        values = {"expires_at": FAR, **fixed, field: value}
        return fill(BadgePrintJob, tenant.ctx, event=event, template_revision=revision, template={}, stock="a4", **values)
    return build


def _offer(tenant, value):
    from apps.accounts.models import User
    from apps.events.hackathons.admission_models import HackathonApplication
    from apps.events.models import EventRegistration
    event, member = _event(tenant), User.objects.create_user(username="r16o-" + uuid4().hex[:10], email=uuid4().hex[:10] + "@example.test")
    registration = fill(EventRegistration, tenant.ctx, event=event, member=member, status="registered", name="Census applicant")
    from apps.events.hackathons.admission_models import HackathonConfig
    fill(HackathonConfig, tenant.ctx, event=event, enabled=True)  # an offer is reminded only while its programme is on
    return fill(HackathonApplication, tenant.ctx, event=event, member=member, registration=registration, state="offered", rsvp_due_at=value)


_WORK = "apps.events.submissions.models_assets.SubmissionAssetWork"
_CONFIG = "apps.events.hackathons.admission_models.HackathonConfig"


def _recording(target):
    def call(invoke, tenant, at, row):
        seen = []
        with mock.patch(target, lambda pk: seen.append(pk)):
            invoke()
        return set(seen)
    return call


def _locked(invoke, tenant, at, row):
    seen = []

    def lock(*, event_id, limit):
        seen.append(event_id)
        return 0
    from apps.makerspaces.models import Makerspace
    with (mock.patch("apps.events.tasks_assets.runtime_active", lambda module: True),
          mock.patch("apps.makerspaces.scheduled_scope.live_space_ids", lambda feature, *_rest: [s.pk for s in Makerspace.objects.all()]),
          mock.patch("apps.events.submissions.deadlines.lock_event_submissions", lock),
          mock.patch("apps.events.submissions.stage_notices.remind_due_stages", lambda: 0)):
        invoke()
    return set(seen)


_TABLE = (
    ("events.submissions.cleanup_schedule", "due_work_ids", (
        (make(_WORK, "next_attempt_at", participant_asset=_asset, state="pending"), "due_lte", timedelta()),
        (make(_WORK, "lease_until", participant_asset=_asset, state="pending", next_attempt_at=lambda t, v: v - DAY), "due_lte", timedelta())),
     lambda invoke, t, at, row: set(invoke(now=at, limit=50)), {"scoped": False}),
    ("events.certificates.print_cleanup", "cleanup_expired", (
        (_job("expires_at", state="queued"), "due_lte", timedelta()),
        (_job("next_cleanup_at", state="cancelled", expires_at=FAR), "due_lte", timedelta())),
     _recording("apps.events.certificates.print_cleanup.cleanup_job"), {"scoped": False}),
    ("events.tasks_assets", "sweep_asset_deadlines_task", (
        (make(_CONFIG, "submission_deadline", event=_event, enabled=True), "due_lte", timedelta()),),
     _locked, {"scoped": False, "expect": lambda row: row.event_id}),
    ("events.staged_forms.rsvp_reminders", "discover", (
        (_offer, "live_gt", timedelta()),
        (_offer, "due_lte", -DAY)),
     lambda invoke, t, at, row: {int(s.subject.split(":")[1]) for s in invoke(t.space, at, 10, None)}, {}),
)

CASES = {}
for _module, _name, _checks, _call, _options in _TABLE:
    _operation = key(_module, _name)
    CASES[_operation] = liveness(_operation, _checks, _call, **_options)
DATABASE_CASES = set(CASES)

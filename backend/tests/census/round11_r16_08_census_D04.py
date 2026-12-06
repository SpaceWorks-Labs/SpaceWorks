"""Round 16 shard 08 (decisions 760, 898): staged-form deadline reminders and the mentor notice sweep, over persisted rows.

Rows are real persisted rows of a fresh tenant (``round11_r5`` liveness table); the stored instant sits at the scenario day's END and the clock at ``end - 1us``, ``end``, ``end + 1us``:

* ``staged_forms.reminders.discover``  an open assignment is discovered while ``opens_at <= now`` (inclusive) and ``effective_due_at > now`` (strict)
* ``staged_forms.reminders.resolve``  the same two edges decide whether a due reminder still resolves to its assignment
* ``staged_forms.notices.eligible``  a queued ``reminder`` notice is deliverable only while ``now < effective_due_at`` (strict)
* ``mentoring.notifications.sweep``  a mentor-desk notice is delivered when ``available_at <= now`` (the due instant itself is due)
"""
from datetime import datetime, timedelta, timezone as dt_timezone
from types import SimpleNamespace as NS
from unittest import mock
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import liveness, make
from tests.census.scenarios_census_D04 import key

HOUR, DAY = timedelta(hours=1), timedelta(days=1)
FAR = datetime(2031, 1, 1, tzinfo=dt_timezone.utc)


def _event(tenant):
    return make("apps.events.models.Event", "starts_at", status="published", ends_at=lambda t, v: v + HOUR)(tenant, FAR)


def _assignment(field):
    """An OPEN stage-form assignment: ``field`` is the stored instant, the other edge sits a day away."""
    def build(tenant, value):
        from apps.events.models import EventRegistration, EventFormRevision, EventStageForm
        from apps.events.staged_forms.response_models import StageFormAssignment
        event = _event(tenant)
        form = fill(EventStageForm, tenant.ctx, event=event, slug="s" + uuid4().hex[:8], title="Census stage", stage="pre_event",
                    state="published", due_after_seconds=86400)
        revision = fill(EventFormRevision, tenant.ctx, event=event, form_key="stage", selector_kind="stage", selector_id=form.pk, revision=1)
        EventStageForm.objects.filter(pk=form.pk).update(current_revision=revision)
        registration = fill(EventRegistration, tenant.ctx, event=event, member=tenant.member, status="registered", name="Census guest",
                            email=uuid4().hex[:8] + "@example.test")
        opens, due = (value, value + DAY) if field == "opens_at" else (value - 30 * DAY, value)
        return fill(StageFormAssignment, tenant.ctx, stage_form=form, event=event, owner_member=tenant.member, registration=registration,
                    trigger_key="k", trigger_revision=1, state="open", pinned_form_revision=revision, triggered_at=value - 40 * DAY,
                    opens_at=opens, base_due_at=due, effective_due_at=due)
    return build


def _discover(invoke, tenant, at, row):
    return {int(subject.subject.split(":")[1]) for subject in invoke(tenant.space, at, 10, None)}


def _resolve(invoke, tenant, at, row):
    from apps.events.staged_forms.reminders import identity
    found = invoke(tenant.space, NS(subject=identity(row), due_at=row.effective_due_at, offset_seconds=-86400), at)
    return {found.pk} if found is not None else set()


def _eligible(invoke, tenant, at, row):
    envelope = NS(source_id=row.pk, makerspace_id=tenant.space.pk, recipient_id=row.owner_member_id, revision=str(row.version),
                  context={"kind": "reminder"})
    return {row.pk} if invoke(envelope) else set()


def _intent(tenant, value):
    from apps.events.mentoring.models_queue import EventHelpRequest, EventHelpType
    from apps.events.mentoring.models_rounds import MentorNotificationIntent
    event = _event(tenant)
    kind = fill(EventHelpType, tenant.ctx, event=event, key="k" + uuid4().hex[:8], claim_minutes=10, expiry_minutes=60, open_limit=1)
    request = fill(EventHelpRequest, tenant.ctx, event=event, type=kind, origin="attendee", summary="Census help", exclusive_until=FAR,
                   raised_by=tenant.member)
    return fill(MentorNotificationIntent, tenant.ctx, event=event, request=request, kind="created", generation=1, available_at=value)


def _sweep(invoke, tenant, at, row):
    from apps.makerspaces.models import Makerspace
    seen = []
    with (mock.patch("apps.makerspaces.scheduled_scope.live_space_ids", lambda source, queryset=None: [s.pk for s in Makerspace.objects.all()]),
          mock.patch("apps.events.mentoring.notifications.deliver_one", lambda pk: seen.append(pk) or True)):
        invoke(limit=100)
    return set(seen)


_TABLE = (
    ("events.staged_forms.reminders", "discover", ((_assignment("effective_due_at"), "live_gt", timedelta()),
                                                    (_assignment("opens_at"), "due_lte", timedelta())), _discover, {}),
    ("events.staged_forms.reminders", "resolve", ((_assignment("effective_due_at"), "live_gt", timedelta()),
                                                   (_assignment("opens_at"), "due_lte", timedelta())), _resolve, {}),
    ("events.staged_forms.notices", "eligible", ((_assignment("effective_due_at"), "live_gt", timedelta()),), _eligible, {}),
    ("events.mentoring.notifications", "sweep", ((_intent, "due_lte", timedelta()),), _sweep, {"scoped": False}),
)
CASES = {}
for _module, _name, _checks, _call, _options in _TABLE:
    _operation = key(_module, _name)
    CASES[_operation] = liveness(_operation, _checks, _call, **_options)
DATABASE_CASES = set(CASES)

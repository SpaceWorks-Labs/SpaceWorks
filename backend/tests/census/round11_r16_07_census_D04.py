"""Round 16 shard 07 (decisions 760, 898): event reminder discovery, resolution and eligibility (registration start, hackathon RSVP deadline).

Rows are real persisted rows of a fresh tenant (``round11_r5`` liveness table); the stored instant sits at the scenario day's END and the clock at ``end - 1us``, ``end``, ``end + 1us``:

* ``reminders.discover_event_reminders``  a registered attendee is discovered while ``now < starts_at <= now + 24 h`` (the default lead)
* ``reminders._eligible``  a due reminder still resolves to its registration only while ``starts_at > now`` (an event that already started is never reminded)
* ``staged_forms.rsvp_reminders.resolve``  an offered application's RSVP reminder resolves while ``rsvp_due_at > now`` (strict)
* ``staged_forms.rsvp_reminders.eligible``  the queued notice is still deliverable while ``now < rsvp_due_at`` (strict)
"""
from datetime import datetime, timedelta, timezone as dt_timezone
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import fill, stamp
from tests.census.round11_r5_world_census_D04 import liveness, make
from tests.census.scenarios_census_D04 import key

HOUR, DAY = timedelta(hours=1), timedelta(days=1)
OLD = datetime(2020, 1, 1, tzinfo=dt_timezone.utc)
FAR = datetime(2031, 1, 1, tzinfo=dt_timezone.utc)
LEAD = timedelta(hours=24)  # reminder_policy.default_reminder_lead_hours()


def _registration(tenant, value):
    from apps.events.models import EventRegistration
    event = make("apps.events.models.Event", "starts_at", status="published", ends_at=lambda t, v: v + HOUR)(tenant, value)
    row = fill(EventRegistration, tenant.ctx, event=event, member=tenant.member, status="registered", name="Census guest",
               email=uuid4().hex[:8] + "@example.test")
    return stamp(row, created_at=OLD)


def _offer(tenant, value):
    from apps.events.hackathons.admission_models import HackathonApplication
    from apps.events.models import EventRegistration
    event = make("apps.events.models.Event", "starts_at", status="published", ends_at=lambda t, v: v + HOUR)(tenant, FAR)
    registration = fill(EventRegistration, tenant.ctx, event=event, member=tenant.member, status="registered", name="Census applicant",
                        email=uuid4().hex[:8] + "@example.test")
    from apps.events.hackathons.admission_models import HackathonConfig
    fill(HackathonConfig, tenant.ctx, event=event, enabled=True)  # an offer is reminded only while its programme is on
    return fill(HackathonApplication, tenant.ctx, event=event, member=tenant.member, registration=registration, state="offered",
                rsvp_due_at=value)


def _discover(invoke, tenant, at, row):
    return {int(subject.subject.split(":")[0]) for subject in invoke(tenant.space, at, 10, None)}


def _due(invoke, tenant, at, row):
    from apps.operations.reminder_members import occurrence_subject
    schedule = NS(kind="starts", offset_seconds=-int(LEAD.total_seconds()), due_at=row.event.starts_at,
                  subject=occurrence_subject(row.pk, row.event.starts_at))
    found = invoke(tenant.space, schedule, at)
    return {found.pk} if found is not None else set()


def _rsvp_resolve(invoke, tenant, at, row):
    from apps.events.staged_forms.command_values import rsvp_identity
    found = invoke(tenant.space, NS(subject=rsvp_identity(row), due_at=row.rsvp_due_at), at)
    return {found.pk} if found is not None else set()


def _rsvp_eligible(invoke, tenant, at, row):
    from apps.events.staged_forms.command_values import canonical_utc
    envelope = NS(source_id=row.pk, makerspace_id=tenant.space.pk, recipient_id=row.member_id, revision=str(row.decision_revision),
                  context={"rsvp_due_at": canonical_utc(row.rsvp_due_at)})
    return {row.pk} if invoke(envelope) else set()


_TABLE = (
    ("events.reminders", "discover_event_reminders", ((_registration, "live_gt", timedelta()), (_registration, "due_lte", -LEAD)),
     _discover, {}),
    ("events.reminders", "_eligible", ((_registration, "live_gt", timedelta()),), _due, {}),
    ("events.staged_forms.rsvp_reminders", "resolve", ((_offer, "live_gt", timedelta()),), _rsvp_resolve, {}),
    ("events.staged_forms.rsvp_reminders", "eligible", ((_offer, "live_gt", timedelta()),), _rsvp_eligible, {}),
)
CASES = {}
for _module, _name, _checks, _call, _options in _TABLE:
    _operation = key(_module, _name)
    CASES[_operation] = liveness(_operation, _checks, _call, **_options)
DATABASE_CASES = set(CASES)

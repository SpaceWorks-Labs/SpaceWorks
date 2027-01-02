"""Round 16 shard 05 (decisions 760, 898): event sweeps and tasks over persisted registrations / certificates.

* ``join_followup._send_for_space``  an ATTENDED non-member is reserved a follow-up once ``ends_at <= now - 24h`` (the policy delay) and only while ``ends_at >= now - 24h - 14 days``
* ``tasks_cloud.resume_certificates_task``  a certificate stuck ``rendering`` is picked up once ``render_started_at <= now - 5 min`` (inclusive)
* ``tasks_invites.send_invite_updates_task``  only the NEWEST calendar sequence of a published event is sent (no clock: the sequence is the fence), one envelope per registered member
* ``tasks_attendance.send_attendance_round_task``  forwards to ``deliver_round`` (reviewed ``composite`` adapter)
"""
from datetime import timedelta
from uuid import uuid4
from unittest import mock

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r15b_world_census_D04 import composite
from tests.census.round11_r5_world_census_D04 import liveness, make, tenants
from tests.census.scenarios_census_D04 import key

HOUR, DAY = timedelta(hours=1), timedelta(days=1)


def _user(label):
    from apps.accounts.models import User
    return User.objects.create_user(username=f"r16-{label}-" + uuid4().hex[:10], email=uuid4().hex[:12] + "@example.test")


def _event(tenant, ends_at=None):
    return make("apps.events.models.Event", "ends_at", status="published", starts_at=lambda t, v: v - HOUR)(
        tenant, ends_at or tenant.world.term.ends_at + 400 * DAY)


def _attendee(tenant, value):
    from apps.events.models import EventRegistration
    return fill(EventRegistration, tenant.ctx, event=_event(tenant, value), member=_user("a"), status="attended",
                name="Census guest", email=uuid4().hex[:8] + "@example.test")


def _certificate(tenant, value):
    from apps.events.models_certificates import EventAttendanceCertificate
    from apps.events.models import EventRegistration
    event = _event(tenant)
    member = _user("c")
    registration = fill(EventRegistration, tenant.ctx, event=event, member=member, status="attended",
                        name="Census guest", email=uuid4().hex[:8] + "@example.test")
    return fill(EventAttendanceCertificate, tenant.ctx, event=event, registration=registration, recipient_member=member,
                recipient_name="Census Guest", event_title="Census event", issuer_name="Census", status="rendering",
                render_started_at=value)


def _followup(invoke, tenant, at, row):
    seen = []
    with mock.patch("apps.events.join_followup.notify_join_followup", lambda registration: seen.append(registration.pk)):
        invoke(tenant.space, at)
    return set(seen)


def _resume(invoke, tenant, at, row):
    from apps.makerspaces.models import Makerspace
    seen = []
    with (mock.patch("apps.makerspaces.scheduled_scope.live_space_ids", lambda feature, *_rest: [s.pk for s in Makerspace.objects.all()]),
          mock.patch("apps.events.certificates.lifecycle.render_certificate", lambda certificate, **_more: seen.append(certificate.pk))):
        invoke(limit=25)
    return set(seen)


def invites(invoke, case, patch):
    from apps.events.models import EventRegistration
    own = tenants(mk_world(case))[0]
    event = _event(own)
    registration = fill(EventRegistration, own.ctx, event=event, member=_user("i"), status="registered",
                        name="Census guest", email=uuid4().hex[:8] + "@example.test")
    seen = []
    patch.setattr("apps.events.registration_invites.update_envelope", lambda row: seen.append(row.pk) or object())
    assert invoke(event.pk, event.calendar_sequence) == 1 and seen == [registration.pk], case.name
    seen.clear()
    assert invoke(event.pk, event.calendar_sequence + 1) == 0 and seen == [], case.name


_TABLE = (
    ("events.join_followup", "_send_for_space", (
        (_attendee, "due_lte", HOUR * 24),
        (_attendee, "live_gte", HOUR * 24 + 14 * DAY)),
     _followup, {}),
    ("events.tasks_cloud", "resume_certificates_task", (
        (_certificate, "due_lte", timedelta(minutes=5)),),
     _resume, {"scoped": False}),
)
CASES = {}
for _module, _name, _checks, _call, _options in _TABLE:
    _operation = key(_module, _name)
    CASES[_operation] = liveness(_operation, _checks, _call, **_options)
_INV, _ATT = key("events.tasks_invites", "send_invite_updates_task"), key("events.tasks_attendance", "send_attendance_round_task")
CASES[_INV] = callable_case(_INV, invites)
CASES[_ATT] = composite(_ATT, (("apps.events.attendance_confirmation", "deliver_round", None),),
                        args=(1,), expect=lambda result: result == 1)
DATABASE_CASES = set(CASES) - {_ATT}

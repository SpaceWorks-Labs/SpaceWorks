"""Round 31 shard 02 (decisions 627, 760, 1012): programme authority windows, persisted New York world, real function bodies.

``active_entitlements`` / ``_candidates`` run against real manual, role and shift sources (each on its own published event, issuer = a Space Manager):

* manual ``valid_until``      live strictly BEFORE the instant (``valid_until > at``)
* manual ``valid_from``       live FROM the instant (``valid_from <= at``)
* role source                 candidate at every clock, but ``live`` drops it once ``event.ends_at <= at`` (the event end instant itself is out)
* shift ``ends_at``/``starts_at``   candidate while ``shift.starts_at <= at < shift.ends_at`` (start inclusive, end exclusive)
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
PERMS = ["check_in"]


def _space():
    from tests.events.ticketing_helpers import event_space
    space = event_space("r31c-" + uuid4().hex[:10])
    space.timezone = "America/New_York"
    space.enabled_features = sorted(set(space.enabled_features) | {"events.volunteering", "events.hackathons", "events.mentoring", "events.mentor_rounds"})
    space.save(update_fields=["timezone", "enabled_features"])
    return space


def _source(space, issuer, kind, *, event_end, window=None, shift=None):
    from apps.events.contributions.models import (EventGrantEntitlement, EventRoleAssignment, EventRolePosting, EventShift, EventShiftAttendance,
                                                  EventShiftSignup)
    from apps.events.models import Event, EventStaffGrant
    from tests.events.ticketing_helpers import account
    event = Event.objects.create(makerspace=space, title="Crew " + kind, status="published", is_public=True, starts_at=event_end - 6 * HOUR,
                                 ends_at=event_end, timezone_name="America/New_York", registration_audience="accounts")
    user = account("r31u-" + uuid4().hex[:10])
    grant = EventStaffGrant.objects.create(event=event, makerspace=space, user=user, granted_by=issuer, permissions=PERMS)
    values = dict(event=event, makerspace=space, grant=grant, source_kind=kind, permissions=PERMS, created_by=issuer, **(window or {}))
    if kind != "manual":
        posting = EventRolePosting.objects.create(event=event, makerspace=space, role="volunteer", title="Crew", state="open",
                                                  opens_at=event_end - 2 * DAY, closes_at=event_end, permission_preset=PERMS)
        role = EventRoleAssignment.objects.create(event=event, makerspace=space, posting=posting, member=user, role="volunteer", state="approved",
                                                  approved_by=issuer, delegated_permissions=PERMS)
        if kind == "role":
            values["role_assignment"] = role
        else:
            starts, ends = shift
            row = EventShift.objects.create(event=event, makerspace=space, posting=posting, starts_at=starts, ends_at=ends, signup_deadline=starts - DAY,
                                            task="Door", permission_preset=PERMS)
            signup = EventShiftSignup.objects.create(event=event, makerspace=space, shift=row, assignment=role, member=user, state="approved", approved_by=issuer)
            EventShiftAttendance.objects.create(event=event, makerspace=space, signup=signup)
            values["shift_signup"] = signup
    return EventGrantEntitlement.objects.create(**values)


def authority(case, patch):
    from apps.events.contributions.authority import _candidates, active_entitlements
    from tests.events.collab_helpers import make_staff
    end = case.bounds[1]
    space = _space()
    issuer = make_staff(space, username="r31-issuer-" + uuid4().hex[:8])
    far = end + 10 * DAY
    probes = (end - EDGE, end, end + EDGE)
    rows = (  # (entitlement, live clauses, candidate clauses)
        (_source(space, issuer, "manual", event_end=far, window={"valid_until": end}), (True, False, False), (True, False, False)),
        (_source(space, issuer, "manual", event_end=far, window={"valid_from": end}), (False, True, True), (False, True, True)),
        (_source(space, issuer, "role", event_end=end), (True, False, False), (True, True, True)),
        (_source(space, issuer, "shift", event_end=far, shift=(end - 2 * HOUR, end)), (True, False, False), (True, False, False)),
        (_source(space, issuer, "shift", event_end=far, shift=(end, end + 2 * HOUR)), (False, True, True), (False, True, True)),
    )
    for index, at in enumerate(probes):
        live = set(active_entitlements(at=at).values_list("pk", flat=True))
        candidates = set(_candidates(at=at).values_list("pk", flat=True))
        for number, (row, live_want, candidate_want) in enumerate(rows):
            assert (row.pk in live) is live_want[index], (case.name, "live", number, at)
            assert (row.pk in candidates) is candidate_want[index], (case.name, "candidates", number, at)


CASES = {
    key("events.contributions.authority", "_candidates"): authority,
    key("events.contributions.authority", "active_entitlements.live"): authority,
}
DATABASE_CASES = set(CASES)

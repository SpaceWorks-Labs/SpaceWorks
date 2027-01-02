"""Round 11 lane ``mm`` shard 03 (decision 760): access/certification grants, expiry reminders and notices.

Shape: a stored ``expires_at`` is compared with ``now`` (strictly after = live) or with a window end built from
the SPACE's local wall clock (``to_local(now) + timedelta(days=N)``, whose UTC length shifts across DST). The
independent oracle for a window end is ``datetime.combine(local_date + N days, local_time, tzinfo=zone)`` - wall
arithmetic written without the product's addition. Each witness runs the REAL function at the five scenarios.
"""
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from django.utils.formats import date_format

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mm_world_census_D04 import (
    access_grant, cert_grant, cert_type, clock, edges3, machines_world, new_machine, new_member)
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)


def wall_plus(instant, days):
    """The instant ``days`` calendar days later on the New York wall clock (same local time of day)."""
    local = instant.astimezone(NY)
    return datetime.combine(local.date() + timedelta(days=days), local.time(), tzinfo=NY)


def rejects(call, error):
    try:
        call()
    except error:
        return True
    return False


def validated(case, invoke, patch):
    """``grant_access``: a grant expiry must be strictly after now; none is allowed; a non-member is refused."""
    from rest_framework.exceptions import ValidationError

    patch.setattr("apps.machines.access_grants_services.require_module_locked", lambda space, module: space)
    patch.setattr("apps.machines.access_grants_services.notify_access", lambda *a: None)
    for at in edges3(case):
        w = machines_world(case, "val")
        clock(patch, at)

        def grant(member, expires):
            return invoke(w.staff, w.space, member, machine=w.machine, expires_at=expires)

        assert grant(w.member, None).expires_at is None, at
        assert grant(w.member, at + EDGE).expires_at == at + EDGE, at
        assert rejects(lambda: grant(w.member, at), ValidationError), at
        assert rejects(lambda: grant(w.member, at - EDGE), ValidationError), at
        assert rejects(lambda: grant(w.stranger.actor, None), ValidationError), at


def revoke_access(case, invoke, patch):
    """``revoke_access``: ``revoked_at`` is the clock at the call and a repeat never moves it."""
    for at in edges3(case):
        w = machines_world(case, "rev")
        grant = access_grant(w)
        clock(patch, at)
        row = invoke(w.staff, grant, reason="left")
        assert (row.revoked_at, row.revoked_by_id) == (at, w.staff.pk), at
        clock(patch, at + HOUR)
        assert invoke(w.staff, grant).revoked_at == at, at


def issue_grant(case, invoke, patch):
    """``issue_grant``: validity is ABSOLUTE days from now; an explicit expiry must be strictly in the future."""
    from rest_framework.exceptions import ValidationError

    for at in edges3(case):
        w = machines_world(case, "issue")
        timed, open_ended = cert_type(w, "Timed", validity_days=30), cert_type(w, "Open")
        clock(patch, at)
        grant = invoke(timed, w.membership, actor=w.staff)
        assert (grant.granted_at, grant.expires_at) == (at, at + timedelta(days=30)), at
        assert invoke(open_ended, w.membership, actor=w.staff).expires_at is None, at
        assert invoke(open_ended, w.membership, actor=w.staff, expires_at=at + EDGE).expires_at == at + EDGE, at
        assert rejects(lambda: invoke(open_ended, w.membership, actor=w.staff, expires_at=at), ValidationError), at
        assert rejects(lambda: invoke(open_ended, w.membership, actor=w.staff, expires_at=at - EDGE), ValidationError), at


def reminder_time(case, invoke, patch):
    """``reminder_time``: 'expired' fires at the instant; 'expiring' is N wall-clock days before it in the space's zone."""
    w = machines_world(case, "rt")
    expires = w.end - timedelta(minutes=90)
    grant = SimpleNamespace(expires_at=expires, certification_type=SimpleNamespace(machine_type_id=w.kind.pk))
    assert invoke(w.space, grant, "expired") == expires
    assert invoke(w.space, grant, "expiring") == wall_plus(expires, -14)  # the default 14-day lead


def eligible_grants(case, invoke, patch):
    """``eligible_grants``: only the longest-remaining live grant of a member+certification notifies (pk breaks ties)."""
    w = machines_world(case, "elig")
    cert = cert_type(w)
    first = cert_grant(cert, w.membership, granted_at=w.start, expires_at=w.end)
    assert {row.pk for row in invoke(w.space)} == {first.pk}
    longer = cert_grant(cert, w.membership, granted_at=w.start, expires_at=w.end + EDGE)
    assert {row.pk for row in invoke(w.space)} == {longer.pk}  # one microsecond longer covers the older one
    tied = cert_grant(cert, w.membership, granted_at=w.start, expires_at=w.end + EDGE)
    assert {row.pk for row in invoke(w.space)} == {tied.pk}  # equal expiry: the later row wins
    foreign = machines_world(case, "elig2")
    cert_grant(cert_type(foreign), foreign.membership, granted_at=w.start, expires_at=w.end)
    assert {row.pk for row in invoke(w.space)} == {tied.pk}  # another tenant never appears


def discover(case, invoke, patch):
    """``discover``: 'expiring' inside the local-wall window, 'expired' from the instant on for a week, never both."""
    w = machines_world(case, "disc")
    now = case.now
    other = cert_type(w, "Other")
    on_time = cert_grant(cert_type(w), w.membership, granted_at=w.start, expires_at=w.end)
    at_edge = cert_grant(other, w.membership, granted_at=w.start, expires_at=wall_plus(now, 14))
    over = cert_grant(cert_type(w, "Over"), w.membership, granted_at=w.start, expires_at=wall_plus(now, 14) + EDGE)

    def found(at):
        return {(row.subject, row.kind) for row in invoke(w.space, at, 50, None)}

    assert found(now) == {(str(on_time.pk), "expiring"), (str(at_edge.pk), "expiring")}
    assert found(w.end - EDGE) == {(str(on_time.pk), "expiring"), (str(at_edge.pk), "expiring"),
                                   (str(over.pk), "expiring")}
    assert found(w.end) == {(str(on_time.pk), "expired"), (str(at_edge.pk), "expiring"), (str(over.pk), "expiring")}
    week = w.end + 7 * DAY  # older than that it is no longer news (decision 2464)
    assert (str(on_time.pk), "expired") in found(week - EDGE)
    assert str(on_time.pk) not in {subject for subject, _kind in found(week)}


def build(case, invoke, patch):
    """``build``: the message exists only on the side of ``expires_at`` the reminder kind names, with a matching due time."""
    w = machines_world(case, "bld")
    cert = cert_type(w, "Build")
    grant = cert_grant(cert, w.membership, granted_at=w.start, expires_at=w.end)
    there = w.end.astimezone(NY)
    local_text = f"{date_format(there, 'DATETIME_FORMAT')} {there:%Z}"

    def reminder(kind, due, offset=0):
        return SimpleNamespace(kind=kind, offset_seconds=offset, subject=str(grant.pk), due_at=due)

    expired, expiring = reminder("expired", w.end), reminder("expiring", wall_plus(w.end, -14))
    message = invoke(w.space, expired, w.end, None)
    assert (message.event, message.title, message.body) == ("expired", "Build", local_text)
    assert invoke(w.space, expired, w.end - EDGE, None) is None  # not expired yet
    assert invoke(w.space, expired, w.end + 7 * DAY - EDGE, None).event == "expired"
    assert invoke(w.space, expired, w.end + 7 * DAY, None) is None  # a week later it is no longer news
    assert invoke(w.space, expiring, w.end - EDGE, None).event == "expiring"
    assert invoke(w.space, expiring, w.end, None) is None  # expired: the advance notice is void
    assert invoke(w.space, reminder("expired", w.end + EDGE), w.end, None) is None  # stale due time
    assert invoke(w.space, reminder("expired", w.end, 1), w.end, None) is None  # non-zero offset
    assert invoke(w.space, reminder("other", w.end), w.end, None) is None


def digest_counts(case, invoke, patch):
    """``counts``: grants expiring in ``(now, now + 14 wall days]`` of the space's zone, per machine type."""
    w = machines_world(case, "cnt")
    now = w.start - timedelta(days=7)  # the window crosses the spring transition in that scenario
    edge = wall_plus(now, 14)
    members = [new_member(w.space, "cnt")[1] for _ in range(4)]
    for membership, expires in zip(members, (now, now + EDGE, edge, edge + EDGE), strict=True):
        cert_grant(cert_type(w, f"C{membership.pk}"), membership, granted_at=w.start - 30 * DAY, expires_at=expires)
    assert invoke(w.space, w.kind.pk, now) == 2  # now + 1us and the exact window end; not now, not past the end
    assert invoke(w.space, w.kind.pk, now + EDGE) == 2  # a later now: the window end moves with it
    assert invoke(w.space, new_machine(w.space, "cnt-other")[0].pk, now) == 0


def digest_discover(case, invoke, patch):
    """``discover`` (digest): one subject per machine type per LOCAL day; the due time is that local midnight."""
    w = machines_world(case, "dd")
    cert = cert_type(w)
    cert_grant(cert, w.membership, granted_at=w.start, expires_at=w.end + 2 * DAY)
    day = f"{w.kind.pk}:{case.day}"
    rows = list(invoke(w.space, case.now, 10, None))
    assert [(row.subject, row.kind, row.due_at) for row in rows] == [(day, "expiring", w.start)]
    rows = list(invoke(w.space, w.end, 10, None))  # the next local midnight is already the next local day
    assert [(row.subject, row.due_at) for row in rows] == [(f"{w.kind.pk}:{(case.date + DAY).isoformat()}", w.end)]
    assert list(invoke(w.space, w.end + 3 * DAY, 10, None)) == []  # the grant has expired


def digest_build(case, invoke, patch):
    """``build`` (digest): valid only for today's LOCAL day and a non-empty count."""
    w = machines_world(case, "db")
    cert_grant(cert_type(w), w.membership, granted_at=w.start, expires_at=w.end + 2 * DAY)

    def reminder(day, offset=0):
        return SimpleNamespace(subject=f"{w.kind.pk}:{day.isoformat()}", kind="expiring", offset_seconds=offset)

    message = invoke(w.space, reminder(case.date), case.now, None)
    assert message.event == "expiring" and "1" in message.body
    assert invoke(w.space, reminder(case.date), w.end, None) is None  # local midnight passed: yesterday's digest
    assert invoke(w.space, reminder(case.date + DAY), w.end, None).event == "expiring"
    assert invoke(w.space, reminder(case.date, 1), case.now, None) is None


def digest_eligible(case, invoke, patch):
    """``eligible_digest``: the envelope's day must equal today's LOCAL date and the type must still have a count."""
    w = machines_world(case, "de")
    cert = cert_type(w)
    cert_grant(cert, w.membership, granted_at=w.start, expires_at=w.end + 2 * DAY)

    def envelope(day):
        return SimpleNamespace(makerspace=w.space, makerspace_id=w.space.pk, source_id=cert.pk, audience="staff",
                               scope={"machine_type_id": w.kind.pk}, context={"day": day.isoformat()},
                               recipient_id=w.staff.pk)

    clock(patch, case.now)
    assert invoke(envelope(case.date)) is True
    assert invoke(envelope(case.date + DAY)) is False  # the UTC date: wrong day in the space
    clock(patch, w.end)
    assert invoke(envelope(case.date)) is False
    assert invoke(envelope(case.date + DAY)) is True


def notify_expiring(case, invoke, patch):
    """``notify_expiring``: notice sent once for grants ending in ``(now, now + 7 days]`` (absolute), at the boundary."""
    from apps.machines.models import MachineAccessGrant

    w = machines_world(case, "nx")
    now = case.now
    week = timedelta(days=7)
    marks = {}
    for tag, expires in (("edge", now + week), ("over", now + week + EDGE), ("now", now), ("soon", now + EDGE)):
        machine = new_machine(w.space, "nx-" + tag)[1]
        marks[tag] = access_grant(w, expires_at=expires, machine=machine)
    assert invoke(now) == 2
    sent = {tag for tag, row in marks.items() if MachineAccessGrant.objects.get(pk=row.pk).expiry_notice_sent_at}
    assert sent == {"edge", "soon"}
    assert invoke(now) == 0  # once per grant


def access_eligible(case, invoke, patch):
    """``eligible`` (machine access): an 'expiring' notice is deliverable only while ``expires_at > now``."""
    from apps.machines.notifications_machine_access import version

    w = machines_world(case, "ae")
    grant = access_grant(w, expires_at=w.end)

    def envelope(event, recipient=None):
        return SimpleNamespace(makerspace_id=w.space.pk, source_id=grant.pk, recipient_id=recipient or w.member.pk,
                               audience="requester", revision=version(grant), event=event)

    for at, live in ((w.end - EDGE, True), (w.end, False), (w.end + EDGE, False)):
        clock(patch, at)
        assert invoke(envelope("expiring")) is live, at
    assert invoke(envelope("granted")) is True  # not time-bound
    assert invoke(envelope("revoked")) is False  # the grant is not revoked
    assert invoke(envelope("granted", w.staff.pk)) is False  # someone else's notice


def certification_coverage(case, invoke, patch):
    """``build_certification_coverage``: certified = live at ``now`` (strictly), expiring_30d = live and ending within 30 days."""
    for at in edges3(case):
        w = machines_world(case, "cov")
        cert = cert_type(w)
        later, third = new_member(w.space, "cov")[1], new_member(w.space, "cov")[1]
        cert_grant(cert, w.membership, granted_at=w.start - DAY, expires_at=w.end)
        cert_grant(cert, later, granted_at=w.start - DAY, expires_at=at + timedelta(days=30))
        cert_grant(cert, third, granted_at=w.start - DAY, expires_at=at + timedelta(days=30) + EDGE)
        clock(patch, at)
        record = invoke(w.space.pk).records[0]
        live_first = at < w.end
        assert record["certified_members"] == 2 + live_first + 0, at
        assert record["expiring_30d"] == 1 + live_first, at


def warranty_status(case, invoke, patch):
    """``get_warranty_status``: compares the warranty DATE with the space's own local 'today'."""
    from apps.machines.serializers_machines import MachineSerializer
    from apps.warranty.models import Warranty
    from apps.warranty.status import STATUS_EXPIRED, STATUS_EXPIRING_SOON, STATUS_UNKNOWN

    w = machines_world(case, "war")
    serializer = MachineSerializer()
    clock(patch, w.end - EDGE)
    assert invoke(serializer, w.machine) == STATUS_UNKNOWN  # no warranty row
    Warranty.objects.create(makerspace=w.space, machine=w.machine, warranty_expires_on=case.date)
    w.machine = type(w.machine).objects.get(pk=w.machine.pk)
    assert invoke(serializer, w.machine) == STATUS_EXPIRING_SOON  # still today in the space (not expired yet)
    clock(patch, w.end)
    assert invoke(serializer, w.machine) == STATUS_EXPIRED  # local midnight: the day has passed


_WITNESSES = (
    ("machines.access_grants_services", "revoke_access", revoke_access, True),
    ("machines.certification_grants", "issue_grant", issue_grant, True),
    ("machines.reminders_certifications", "reminder_time", reminder_time, True),
    ("machines.reminders_certifications", "eligible_grants", eligible_grants, True),
    ("machines.reminders_certifications", "discover", discover, True),
    ("machines.reminders_certifications", "build", build, True),
    ("machines.reminders_certification_digest", "counts", digest_counts, True),
    ("machines.reminders_certification_digest", "discover", digest_discover, True),
    ("machines.reminders_certification_digest", "build", digest_build, True),
    ("machines.notifications_p2_certifications", "eligible_digest", digest_eligible, True),
    ("machines.notifications_machine_access", "notify_expiring", notify_expiring, True),
    ("machines.notifications_machine_access", "eligible", access_eligible, True),
    ("machines.reports_certifications", "build_certification_coverage", certification_coverage, True),
    ("machines.serializers_machines", "MachineSerializer.get_warranty_status", warranty_status, True),
)
CASES = {key(module, name): callable_case(key(module, name), lambda invoke, scenario, patch, w=witness:
                                          w(scenario, invoke, patch))
         for module, name, witness, _ in _WITNESSES}
DATABASE_CASES = set(CASES)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_c_census_D04.py). Where each rule is read now is named beside it.
_GRANT = key("machines.access_grants_services", "grant_access")
MOVED_CASES = {_GRANT: callable_case(_GRANT, lambda invoke, scenario, patch: validated(scenario, invoke, patch))}
MOVED_DATABASE = set(MOVED_CASES)

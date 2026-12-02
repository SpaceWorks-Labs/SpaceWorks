"""Round 11 round-10 shard 10 (decision 832): membership term history and the member dashboard - the renewal world of shard 08.

* ``member_dashboard_service._term_notices`` / ``notices``  "ending soon" is ``ends_at - now <= 7 days`` and a loan is "due soon" when
  ``due_at - now <= 1 day``: whole ``timedelta`` comparisons (inclusive), never floored ``.days``
* ``member_dashboard_service.loan_history``  ``returned_late`` is ``returned_at > due_at`` between two stored instants
* ``membership_term_history.record_opened``  an UPCOMING row exists only while ``starts_at > now``; ACTIVE is always written
* ``membership_term_history.record_expiry``  ENDED when a successor starts at or after the end, else GRACE then LAPSED, the lapse at the
  term's grace end (the LOCAL midnight two WALL days after the end)
* ``membership_plan_services._start_for``  a staff-opened term follows the current term's end; after it ends, a late renewal inside the
  grace window is backdated to the old end, outside it starts now
"""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.round11_r8_world_census_D04 import term_of_new_member
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
DAY = timedelta(days=1)


def _midnight(day):
    return datetime.combine(day, time.min, tzinfo=NY)


def _graced(tenant, ends, days=2):
    term = term_of_new_member(tenant, ends, ends=True)
    term.plan.auto_renew, term.plan.renewal_grace_days = True, days
    term.plan.save()
    return term


def term_notices(invoke, case, patch):
    now = case.now
    week = timedelta(days=7)
    base = {"current": True, "blocks_borrowing": False, "plan_name": "Census"}
    for ends, soon in ((now + week - EDGE, True), (now + week, True), (now + week + EDGE, False)):
        events = [row["event"] for row in invoke(dict(base, ends_at=ends), now)]
        assert events == (["term_ending_soon"] if soon else []), (case.name, ends)
    assert [row["event"] for row in invoke(dict(base, current=False, ends_at=now), now)] == ["term_lapsed"]
    assert invoke(None, now) == []


def dashboard_notices(invoke, case, patch):
    from apps.separability import tombstones
    freeze(patch, case.now)
    patch.setattr(tombstones, "app_is_tombstoned", lambda name: True)  # the booking section reads rows of its own
    from apps.makerspaces.models import MakerspaceMembership
    world = mk_world(case)  # freeze_notices reads membership.makerspace and filters its own freeze rows by membership.pk: the persisted membership
    membership = MakerspaceMembership.objects.get(user=world.member, makerspace=world.space)
    for due, soon in ((case.now + DAY - EDGE, True), (case.now + DAY, True), (case.now + DAY + EDGE, False)):
        feed = invoke(membership, {"active_hardware_loans": [{"due_at": due, "overdue": False}]})
        assert [row["event"] for row in feed] == (["loan_due_soon"] if soon else []), (case.name, due)
    feed = invoke(membership, {"active_hardware_loans": [{"due_at": case.now - EDGE, "overdue": True}]})
    assert [row["event"] for row in feed] == ["loan_overdue"]


def loan_history(invoke, case, patch):
    from apps.hardware_requests.models import PublicToolLoan
    own = tenants(mk_world(case))[0]
    end = case.bounds[1]
    for returned, late in ((end - EDGE, False), (end, False), (end + EDGE, True)):
        fill(PublicToolLoan, own.ctx, makerspace=own.space, requester=own.member, status=PublicToolLoan.Status.RETURNED,
             due_at=end, returned_at=returned)
    rows = invoke(own.space.pk, own.member)
    assert sorted((row["returned_late"], row["returned_at"]) for row in rows) == [
        (False, end - EDGE), (False, end), (True, end + EDGE)], case.name


def record_opened(invoke, case, patch):
    from apps.makerspaces.models import MembershipTermStatusEvent
    own = tenants(mk_world(case))[0]
    start = case.bounds[1]
    for now, rows in ((start - EDGE, ["upcoming", "active"]), (start, ["active"]), (start + EDGE, ["active"])):
        term = term_of_new_member(own, start, ends=False)
        MembershipTermStatusEvent.objects.filter(term=term).delete()
        invoke(term, now=now)
        got = sorted(MembershipTermStatusEvent.objects.filter(term=term).values_list("status", flat=True))
        assert got == sorted(rows), (case.name, now)


def record_expiry(invoke, case, patch):
    from apps.makerspaces.models import MembershipTerm, MembershipTermStatusEvent
    end, grace = case.bounds[1], _midnight(case.date + 3 * DAY)
    for successor, expect in ((end - EDGE, {("grace", end), ("lapsed", grace)}), (end, {("ended", end)})):
        own = tenants(mk_world(case))[0]
        term = _graced(own, end)
        MembershipTerm.objects.create(membership=term.membership_row, plan=term.plan, starts_at=successor,
                                      ends_at=end + 30 * DAY)
        MembershipTermStatusEvent.objects.filter(term=term).delete()
        invoke(term)
        got = set(MembershipTermStatusEvent.objects.filter(term=term).values_list("status", "effective_at"))
        assert got == expect, (case.name, successor, got)


def start_for(invoke, case, patch):
    end, grace = case.bounds[1], _midnight(case.date + 3 * DAY)
    probes = ((end - EDGE, end), (end, end), (end + EDGE, end), (grace, end), (grace + EDGE, grace + EDGE))
    own = tenants(mk_world(case))[0]
    term = _graced(own, end)
    for now, start in probes:
        assert invoke(term.membership_row, term.plan, now) == start, (case.name, now)


_DASH, _HISTORY = "makerspaces.member_dashboard_service", "makerspaces.membership_term_history"
_ROWS = ((_DASH, "_term_notices", term_notices), (_DASH, "notices", dashboard_notices), (_DASH, "loan_history", loan_history),
         (_HISTORY, "record_opened", record_opened), (_HISTORY, "record_expiry", record_expiry),
         ("makerspaces.membership_plan_services", "_start_for", start_for))
CASES = {key(module, name): callable_case(key(module, name), exercise) for module, name, exercise in _ROWS}
DATABASE_CASES = set(CASES) - {key(_DASH, "_term_notices")}

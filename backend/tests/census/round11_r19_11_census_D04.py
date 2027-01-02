"""Round 19 shard 11 (decisions 627, 898-elapsed, 760): the member dashboard pause notices.

* ``membership_freeze.freeze_notices``  an ACTIVE pause says "resumes on DATE" with the space-LOCAL date of ``resume_at`` (midnight local is the new day, one microsecond before it the old one);
  a RESUMED pause is announced for ``now - resumed_at <= 14 days`` (ELAPSED, INCLUSIVE: 14 x 24 h, not 14 local days)
"""
from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r19_world_census_D04 import DAY, EDGE, mk_world
from tests.census.scenarios_census_D04 import key


def freeze_notices(invoke, case, patch):
    from apps.makerspaces import membership_freeze
    from apps.makerspaces.models import MakerspaceMembership
    from apps.makerspaces.models_membership_freeze import MembershipFreeze
    w = mk_world(case)
    membership = MakerspaceMembership.objects.get(user=w.member, makerspace=w.space)
    start, end = case.bounds
    patch.setattr(membership_freeze, "freeze_on", lambda space: True)  # the module / feature switch is not the subject
    for age, (resume_at, local_day) in enumerate(((end - EDGE, case.date), (end, case.date + DAY))):  # newest pause first (the feed is ordered by start)
        MembershipFreeze.objects.filter(membership=membership).update(status="resumed", resumed_at=start, shifted_seconds=0)
        fill(MembershipFreeze, w.ctx, makerspace=w.space, membership=membership, term=w.term, starts_at=start - (3 - age) * DAY, resume_at=resume_at)
        feed = invoke(membership, start)
        assert [row["event"] for row in feed[:1]] == ["membership_paused"] and local_day.isoformat() in feed[0]["body"], (case.name, resume_at, feed)
    MembershipFreeze.objects.filter(membership=membership).delete()
    fill(MembershipFreeze, w.ctx, makerspace=w.space, membership=membership, term=w.term, starts_at=start - 30 * DAY, resume_at=start - 20 * DAY,
         status="resumed", resumed_at=start, shifted_seconds=0)
    for now, announced in ((start + 14 * DAY, True), (start + 14 * DAY + EDGE, False)):
        assert bool([row for row in invoke(membership, now) if row["event"] == "membership_resumed"]) is announced, (case.name, now)


_K = key("makerspaces.membership_freeze", "freeze_notices")
CASES = {_K: callable_case(_K, freeze_notices)}
DATABASE_CASES = {_K}

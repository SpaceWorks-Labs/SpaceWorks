"""Round 20 shard 02 (decisions 627, 760): donation due-date sweeps, the campaign window, legacy refresh sessions.

* ``pledges.due_pledge_ids(limit, today)``      ``next_due_on <= today`` (INCLUSIVE, a DATE the caller derives from the space's local day), ordered ``next_due_on, pk``, tenant-scoped
* ``tasks.due_perk_ids(limit, today)``          ``due_on <= today + 7`` CALENDAR days (a date plus a day count, never a clock), unfulfilled / unreminded / live-sponsor only
* ``reports_sponsors._in_range``                a report range ``[start, end)`` is the space-LOCAL day span: ``due_on`` between ``local(start).date`` and ``local(end).date`` (end exclusive),
                                                OR a perk fulfilled inside ``[start, end)``; an undated perk always stays
* ``services.open_campaign``                    a donor reaches a campaign from ``starts_at`` (inclusive) until ``ends_at`` (exclusive)
* ``web_sessions.legacy_sessions``              an outstanding refresh token without ``sid`` is listed while ``expires_at > now`` (strict)
"""
from datetime import timedelta
from unittest import mock

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp
from tests.census.round11_r5_world_census_D04 import liveness, make, tenants
from tests.census.round11_r8_world_census_D04 import ZERO
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)
_D = "payments.donations."


def _live():
    from apps.makerspaces.models import Makerspace
    return mock.patch("apps.makerspaces.scheduled_scope.live_space_ids", lambda source, queryset=None: {s.pk for s in Makerspace.objects.all()})


def _pledge(tenant, day, **extra):
    from apps.payments.donations.models_donations import DonationPledge
    return fill(DonationPledge, tenant.ctx, makerspace=tenant.space, amount=5, currency="usd", starts_on=day - 30 * DAY, next_due_on=day,
                created_by=tenant.actor, **extra)


def _perk(tenant, **extra):
    from apps.payments.donations.models_sponsors import Sponsor, SponsorPerk
    sponsor = extra.pop("sponsor", None) or fill(Sponsor, tenant.ctx, makerspace=tenant.space, name="Census sponsor")
    return fill(SponsorPerk, tenant.ctx, makerspace=tenant.space, sponsor=sponsor, description="perk", **extra)


def due_pledges(invoke, case, patch):
    today = case.date
    own, other = tenants(mk_world(case))
    with _live():
        rows = {offset: _pledge(own, today + offset * DAY) for offset in (-1, 0, 1)}
        foreign = _pledge(other, today)
        got = invoke(100, today)
        ours = {r.pk for r in rows.values()}
        assert [p for p in got if p in ours] == [rows[-1].pk, rows[0].pk], (case.name, got)  # inclusive, ordered next_due_on
        assert rows[1].pk not in got and foreign.pk in got, case.name
        assert foreign.pk not in invoke(100, today, makerspace_ids=[own.space.pk]), case.name
        from django.core.cache import cache
        cache.clear()  # sweeps take turns: a lost place starts the round at the first due row
        assert invoke(1, today) == [rows[-1].pk], case.name
        paused = _pledge(own, today - 2 * DAY, status="paused")
        assert paused.pk not in invoke(100, today), case.name


def due_perks(invoke, case, patch):
    today = case.date
    own, other = tenants(mk_world(case))
    with _live():
        rows = {offset: _perk(own, due_on=today + offset * DAY) for offset in (6, 7, 8)}
        foreign = _perk(other, due_on=today + 7 * DAY)
        got = invoke(100, today)
        assert rows[6].pk in got and rows[7].pk in got and rows[8].pk not in got, (case.name, got)
        assert foreign.pk in got and foreign.pk not in invoke(100, today, makerspace_ids=[own.space.pk]), case.name
        done = _perk(own, due_on=today, fulfilled_at=case.bounds[0])
        reminded = _perk(own, due_on=today, reminded_on=today)
        undated = _perk(own)
        archived = _perk(own, due_on=today)
        stamp(archived.sponsor, archived_at=case.bounds[0])
        later = set(invoke(100, today))
        assert not ({done.pk, reminded.pk, undated.pk, archived.pk} & later), case.name


def in_range(invoke, case, patch):
    from apps.payments.donations.models_sponsors import SponsorPerk
    start, end = case.bounds
    today = case.date
    own, _ = tenants(mk_world(case))
    due = {offset: _perk(own, due_on=today + offset * DAY) for offset in (-1, 0, 1)}
    undated = _perk(own)
    fulfilled = {name: _perk(own, due_on=today - 5 * DAY, fulfilled_at=at)
                 for name, at in (("before", start - EDGE), ("start", start), ("last", end - EDGE), ("end", end))}
    got = set(invoke(SponsorPerk.objects.filter(makerspace=own.space), own.space, (start, end)).values_list("pk", flat=True))
    assert due[0].pk in got and due[-1].pk not in got and due[1].pk not in got, (case.name, "due_on is the local day", got)
    assert undated.pk in got, case.name
    assert fulfilled["start"].pk in got and fulfilled["last"].pk in got, case.name
    assert fulfilled["before"].pk not in got and fulfilled["end"].pk not in got, case.name  # [start, end)


_CAMPAIGN = {"currency": "usd", "name": "Census", "slug": "census"}
_ENDS = make("apps.payments.donations.models_donations.DonationCampaign", "ends_at", **_CAMPAIGN)
_STARTS = make("apps.payments.donations.models_donations.DonationCampaign", "starts_at", **_CAMPAIGN)


def _open(invoke, tenant, at, row):
    from apps.payments.donations.gates import DonationRefused
    try:
        invoke(tenant.space, row.pk)
    except DonationRefused:
        return []
    return [row.pk]


def _token(tenant, value):
    from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
    from rest_framework_simplejwt.tokens import RefreshToken
    row = OutstandingToken.objects.get(jti=RefreshToken.for_user(tenant.member)["jti"])
    stamp(row, expires_at=value)
    row.refresh_from_db()
    return row


def _sessions(invoke, tenant, at, row):
    return list(invoke(tenant.member))


CASES = {
    key(_D + "pledges", "due_pledge_ids"): callable_case(key(_D + "pledges", "due_pledge_ids"), due_pledges),
    key(_D + "tasks", "due_perk_ids"): callable_case(key(_D + "tasks", "due_perk_ids"), due_perks),
    key(_D + "reports_sponsors", "_in_range"): callable_case(key(_D + "reports_sponsors", "_in_range"), in_range),
    key(_D + "services", "open_campaign"): liveness(key(_D + "services", "open_campaign"), ((_ENDS, "live_gt", ZERO), (_STARTS, "due_lte", ZERO)), _open),
    key("accounts.web_sessions", "legacy_sessions"): liveness(key("accounts.web_sessions", "legacy_sessions"), ((_token, "live_gt", ZERO),), _sessions),
}
DATABASE_CASES = set(CASES)

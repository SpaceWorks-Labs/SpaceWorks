"""Round 19 shard 07 (decisions 627, 760): events promo codes, invitations and the series allowlist - stored expiry instants.

A code / invitation is usable while ``expires_at > now`` (STRICT: it is dead AT the stored instant) and only until revoked; creating one with ``expires_at <= now`` is refused; a
revocation records the clock.  The feature switches (``events.promo_codes`` / ``events.invites`` / ``events.series_invites``), the organisation-audience gate and the quota are not the
subject and are pinned open; the event/series authority, tenant scoping and the instant comparison are real.

* ``promos.create_promo`` / ``redeem_promo`` / ``revoke_promo``
* ``invites.create_invite`` / ``redeem_invite_locked`` / ``resolve_for_account_locked`` / ``revoke_invite`` / ``_admission``
* ``series_invites.add`` / ``revoke`` / ``allowlisted_locked``
"""
from datetime import time, timedelta
from types import SimpleNamespace as NS

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r18_world_census_D04 import NY
from tests.census.round11_r19_world_census_D04 import DAY, stored
from tests.census.scenarios_census_D04 import key

CODE = "census-code"
ALWAYS = (True, True, True)  # a revocation succeeds at every probe clock and records that clock
HOUR = timedelta(hours=1)


def _event(tenant, value):
    from apps.events.models import Event
    event = fill(Event, tenant.ctx, makerspace=tenant.space, status="published", starts_at=value + 30 * DAY, ends_at=value + 31 * DAY)
    event._probe = value
    return event


def _series(tenant, value):
    from apps.events.models import EventSeries
    series = fill(EventSeries, tenant.ctx, makerspace=tenant.space, duration_minutes=60,
                  recurrence_timezone="America/New_York", dtstart_local_date=value.astimezone(NY).date(), dtstart_local_time=time(9, 0))
    series._probe = value
    return series


def _promo(tenant, value):
    from apps.events.invites import code_digest
    from apps.events.models import EventPromoCode
    event = _event(tenant, value)
    return EventPromoCode.objects.create(event=event, makerspace=tenant.space, code_digest=code_digest(CODE, "promo"), percent_off=10, amount_off=0,
                                         max_uses=1, expires_at=value, kind="discount", applies_per="ticket")


def _invite(email=False):
    def build(tenant, value):
        from apps.accounts.models import User
        from apps.events.invites import code_digest
        from apps.events.models import EventInvite
        event = _event(tenant, value)
        User.objects.filter(pk=tenant.member.pk).update(email_verified_at=value - 400 * DAY)
        tenant.member.refresh_from_db()
        return EventInvite.objects.create(event=event, makerspace=tenant.space, code_digest=code_digest(CODE, "invite"), max_uses=1, expires_at=value,
                                          email_digest=code_digest(tenant.member.email, "email") if email else "")
    return build


def _series_invite(tenant, value):
    from apps.events.invites import code_digest
    from apps.events.models import EventInvite
    series = _series(tenant, value)
    tenant.member.email_verified_at = value
    row = EventInvite.objects.create(series=series, makerspace=tenant.space, email_digest=code_digest(tenant.member.email, "email"), expires_at=value)
    row._event = NS(series_id=series.pk, makerspace=tenant.space)  # an occurrence of the series (only its series and space are read)
    return row


def _opened(patch):
    """Pin the feature / audience / quota switches open and the programme lock context declared (none of them is the subject)."""
    from apps.events import invites, promos, series_invites
    for module in (invites, promos, series_invites):
        patch.setattr(module, "require_feature", lambda event, feature: None)
    patch.setattr(series_invites, "feature_enabled", lambda space, feature: True)
    patch.setattr(invites, "_locked_context", lambda event, member: None)
    patch.setattr("apps.events.organization_audience.require_organization_audience", lambda event, member: None)
    patch.setattr("apps.managed_hosting.extra_quotas.check_extra_quota", lambda space, name, **_more: None)


def _attempt(call):
    from rest_framework.exceptions import NotFound, ValidationError

    def run(invoke, tenant, at, row):
        try:
            result = call(invoke, tenant, at, row)
        except (NotFound, ValidationError):
            return False
        return True if result is None else bool(result)
    return run


def _stamps(call):
    """A revoke call records the clock: the stored ``revoked_at`` is the instant of the call, whichever probe."""
    def run(invoke, tenant, at, row):
        revoked = call(invoke, tenant, at, row)
        assert revoked.revoked_at == at, (at, revoked.revoked_at)
        return True
    return run


_ARG = dict(percent_off=10, max_uses=1)
_E = "events."
_ROWS = (
    ("promos", "revoke_promo", (_promo, ALWAYS, timedelta()), _stamps(lambda invoke, t, at, row: invoke(row, actor=t.actor))),
    ("invites", "revoke_invite", (_invite(), ALWAYS, timedelta()), _stamps(lambda invoke, t, at, row: invoke(row, actor=t.actor))),
    ("series_invites", "add", (_series, "live_gt", timedelta()), _attempt(lambda invoke, t, at, row: invoke(row, actor=t.actor, emails=["a@example.test"], expires_at=row._probe))),
    ("series_invites", "revoke", (_series_invite, ALWAYS, timedelta()), _stamps(lambda invoke, t, at, row: invoke(row, actor=t.actor))),
    ("series_invites", "allowlisted_locked", (_series_invite, "live_gt", timedelta()), lambda invoke, t, at, row: invoke(row._event, t.member) is not None),
)
CASES = {}
for _module, _name, _check, _call in _ROWS:
    _operation = key(_E + _module, _name)
    CASES[_operation] = stored(_operation, (_check,), _call, scoped=False, flag=True, per_probe=_name in {"create_promo", "create_invite", "add"} or "revoke" in _name,
                               prepare=_opened)
DATABASE_CASES = set(CASES)

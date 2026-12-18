"""Round 11 round-8 shard 08 (decision 832): checkout holds, promo / guest-pass validity, live membership terms.

All stored instants are the scenario day's END in New York; the clock probes ``end - 1us``, ``end``, ``end + 1us``.

* ``orders_settlement._hold_live``  a checkout hold is live while ``expires_at > now`` and unreleased (``live_gt``)
* ``orders_codes._live``  a promo code is redeemable while ``expires_at > now`` (``live_gt``); a revoked one never is
* ``guest_pass_queries.active_pass_for``  a pass covers ``valid_from <= at`` (``due_lte``) and ``at < valid_until``
  (``live_gt``); ``presence.guest_guard.planning_pass_for`` only needs ``at < valid_until`` (``live_gt``)
* ``card_designs.holders_member.live_terms``  a term counts from ``starts_at <= now`` (``due_lte``) until its
  grace ends (``grace_until > now``, ``live_gt``)
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r7_world_census_D04 import event, hold
from tests.census.round11_r8_world_census_D04 import ZERO, liveness, new_user, term_of_new_member
from tests.census.scenarios_census_D04 import key

CODE = "R8-CODE"


def _live_hold(tenant, value):
    return hold(tenant, value)


def _released_hold(tenant, value):
    return hold(tenant, value, released=True)


def _hold_is_live(invoke, tenant, at, row):
    return invoke(row.order)[1]


def _promo(tenant, value, **extra):
    from apps.events.invites import code_digest
    from apps.events.models import EventPromoCode
    parent = event(tenant, value)
    return fill(EventPromoCode, tenant.ctx, event=parent, makerspace=tenant.space, code_digest=code_digest(CODE, "promo"),
                percent_off=10, max_uses=5, uses=0, expires_at=value, **extra)


def _revoked_promo(tenant, value):
    return _promo(tenant, value, revoked_at=value - timedelta(days=1))


def _redeem(invoke, tenant, at, row):
    return invoke(row.event, CODE)


def _pass(tenant, value, **window):
    from datetime import date
    from apps.makerspaces.models import GuestPass
    values = {"makerspace": tenant.space, "holder": new_user("r8-gp"), "kind": "event", "status": "active",
              "valid_from": value - timedelta(days=1), "valid_until": value + timedelta(days=1),
              "pass_date": date(2024, 1, 1)}
    values.update(window)
    return GuestPass.objects.create(**values)


def _pass_ends(tenant, value):
    return _pass(tenant, value, valid_until=value)


def _pass_starts(tenant, value):
    return _pass(tenant, value, valid_from=value)


def _pass_revoked(tenant, value):
    return _pass(tenant, value, valid_until=value, status="revoked")


def _holder_pass(invoke, tenant, at, row):
    found = invoke(row.holder, tenant.space, at)
    return [found.pk] if found else []


def _term_grace(tenant, value):
    return term_of_new_member(tenant, value - timedelta(days=1), ends=True, grace_until=value)


def _term_starts(tenant, value):
    return term_of_new_member(tenant, value, ends=False)


def _terms(invoke, tenant, at, row):
    return invoke(row.membership_row, at)


_PASS = ((_pass_ends, "live_gt", ZERO), (_pass_starts, "due_lte", ZERO), (_pass_revoked, "never", ZERO))
_TABLE = (
    ("events.orders_settlement", "_hold_live",
     ((_live_hold, "live_gt", ZERO), (_released_hold, "never", ZERO)), _hold_is_live, {"scoped": False, "flag": True}),
    ("events.orders_codes", "_live",
     ((_promo, "live_gt", ZERO), (_revoked_promo, "never", ZERO)), _redeem, {"scoped": False}),
    ("makerspaces.guest_pass_queries", "active_pass_for", _PASS, _holder_pass, {"scoped": False}),
    ("presence.guest_guard", "planning_pass_for", (_PASS[0], _PASS[2]), _holder_pass, {"scoped": False}),
    ("card_designs.holders_member", "live_terms",
     ((_term_grace, "live_gt", ZERO), (_term_starts, "due_lte", ZERO)), _terms, {"scoped": False}),
)

CASES = {}
for _module, _name, _checks, _call, _options in _TABLE:
    _operation = key(_module, _name)
    CASES[_operation] = liveness(_operation, _checks, _call, **_options)
DATABASE_CASES = set(CASES)

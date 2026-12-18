"""Round 11 round-11 shard 08 (decision 832): event ticket transfer links and the pay window - ONE event registration world.

The event comes from ``round11_r7_world.event`` (published, starting a day after the instant: nothing about the event itself is at a
boundary); the instant under test is the scenario day's END in New York, probed at ``end - 1us`` / ``end`` / ``end + 1us``:

* ``transfers.find_offer``  a pending transfer link works while ``expires_at > now`` (strict) and is refused at the instant
* ``pay_window.open_for``  the window closes ``WINDOW`` (24 ELAPSED hours) after it opens, never at a local time
* ``pay_window._expire``  an overdue registration (``pay_by <= now``) is released / cleared AT the instant and not a microsecond before; with no
  pending charge the sweep only clears ``pay_by`` (the oracle: ``pay_by`` is gone exactly when the row is due)
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import freeze, liveness, tenants
from tests.census.round11_r7_world_census_D04 import event
from tests.census.round11_r8_world_census_D04 import ZERO, effect
from tests.census.scenarios_census_D04 import key


def _registration(tenant, at, **extra):
    from apps.events.models import EventRegistration
    return fill(EventRegistration, tenant.ctx, event=event(tenant, at), member=tenant.member, status="registered", **extra)


def _transfer(tenant, value):
    from apps.events.models import EventTicketTransfer
    from apps.events.orders_attendees import token_digest
    token = "r11-" + uuid4().hex
    row = fill(EventTicketTransfer, tenant.ctx, makerspace=tenant.space, registration=_registration(tenant, value),
               from_member=tenant.actor, to_email="census@example.test", token_digest=token_digest(token), status="pending",
               expires_at=value)
    row.token = token
    return row


def _overdue(tenant, value):
    return _registration(tenant, value, pay_by=value)


def _found(invoke, tenant, at, row):
    from apps.events.orders_errors import OrderRefused
    try:
        invoke(row.token)
    except OrderRefused:
        return []
    return [row.pk]


def _sweep(invoke, tenant, at, row):
    invoke(row.event, registration_id=row.pk, actor=None)


def open_window(invoke, case, patch):
    from apps.events.pay_window import WINDOW
    own = tenants(mk_world(case))[0]
    registration = _registration(own, case.now)
    freeze(patch, case.bounds[1])
    from apps.events.services_write_boundary import write_boundary
    with write_boundary(registration.event, lock_only_tenants=(),
        pii_tenants=(registration.event.makerspace_id,), write_tenants=(registration.event.makerspace_id,),
        actor=own.actor, account_ids=(own.member.pk,), command="services_registration_state.promote_registration",
        revalidate=lambda fresh: None):  # the notice writes private event rows: callers always hold the boundary
        deadline = invoke(registration, NS(status="pending"), own.actor)
    assert deadline == case.bounds[1] + WINDOW, case.name
    registration.refresh_from_db()
    assert registration.pay_by == case.bounds[1] + WINDOW and WINDOW == timedelta(hours=24), case.name


_T, _W = "events.transfers", "events.pay_window"
CASES = {
    key(_T, "find_offer"): liveness(key(_T, "find_offer"), ((_transfer, "live_gt", ZERO),), _found, scoped=False),
    key(_W, "open_for"): callable_case(key(_W, "open_for"), open_window),
    key(_W, "_expire"): liveness(key(_W, "_expire"), ((_overdue, "due_lte", ZERO),), effect(_sweep, lambda row: row.pay_by is None),
                                 scoped=False, per_probe=True),
}
DATABASE_CASES = set(CASES)

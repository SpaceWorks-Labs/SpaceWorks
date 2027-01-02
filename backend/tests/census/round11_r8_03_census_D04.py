"""Round 11 round-8 shard 03 (decision 832): public event discovery and ticket sales windows from ONE table.

Reuses the r7 event builders (``round11_r7_world_census_D04``); the contracts are those of ``liveness``
(the stored instant sits at the scenario day's END in New York, the clock probes ``end - 1us``, ``end``, ``end + 1us``):

* ``website_visibility.discover_events`` and ``inventory.public_offers.next_events``  list an event until it ENDS:
  ``ends_at >= now`` (``live_gte``); an event of another space, an unlisted or an offline-page event is never listed
* ``ticketing.available_ticket_types``  on sale while ``sales_start_at <= now`` (``due_lte``) and ``sales_end_at > now``
  (``live_gt``); an inactive type is never on sale
"""
from datetime import timedelta

from tests.census.round11_r8_world_census_D04 import ZERO, liveness
from tests.census.round11_r7_world_census_D04 import event, ticket_type
from tests.census.scenarios_census_D04 import key


def _listed(tenant, value, **extra):
    shape = {"starts_at": value - timedelta(hours=2), "ends_at": value, "is_public": True, "page_state": "live",
             "listing": "listed"}
    shape.update(extra)
    return event(tenant, value, **shape)


def _unlisted(tenant, value):
    return _listed(tenant, value, listing="unlisted")


def _offline(tenant, value):
    return _listed(tenant, value, page_state="offline")


def _discover(invoke, tenant, at, row):
    return invoke([tenant.space])


def _next(invoke, tenant, at, row):
    from apps.makerspaces.models import Makerspace
    Makerspace.objects.filter(pk=tenant.space.pk).update(public_site_enabled=True)
    tenant.space.refresh_from_db()
    found = invoke([tenant.space]).get(tenant.space.pk)
    return [row.pk] if found and found["title"] == row.title else []


def _sold_until(tenant, value, **extra):
    parent = event(tenant, value)
    return ticket_type(tenant, parent, sales_end_at=value, **extra)


def _sold_from(tenant, value):
    parent = event(tenant, value)
    return ticket_type(tenant, parent, sales_start_at=value)


def _inactive(tenant, value):
    return _sold_until(tenant, value, is_active=False)


def _types(invoke, tenant, at, row):
    return invoke(row.event)


_TABLE = (
    ("events.website_visibility", "discover_events",
     ((_listed, "live_gte", ZERO), (_unlisted, "never", ZERO), (_offline, "never", ZERO)), _discover, {}),
    ("inventory.public_offers", "next_events",
     ((_listed, "live_gte", ZERO), (_unlisted, "never", ZERO)), _next, {"scoped": False}),
    ("events.ticketing", "available_ticket_types",
     ((_sold_until, "live_gt", ZERO), (_sold_from, "due_lte", ZERO), (_inactive, "never", ZERO)), _types,
     {"scoped": False}),
)

CASES = {}
for _module, _name, _checks, _call, _options in _TABLE:
    _operation = key(_module, _name)
    CASES[_operation] = liveness(_operation, _checks, _call, **_options)
DATABASE_CASES = set(CASES)

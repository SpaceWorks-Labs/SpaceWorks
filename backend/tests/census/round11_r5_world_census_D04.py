"""Round 11 lane ``r5`` (decision 760): ONE data-driven builder for stored-instant boundary families.

Shape: a stored row carries one absolute instant (``expires_at``, ``next_attempt_at``, ``blocked_until`` ...) and a real
function asks the database whether the row is live / due at ``now``. The contract is one of four microsecond rules
(``MODES``); the day is never involved, so the instant is the scenario day's END (the next local midnight in New York,
a different instant from the UTC midnight in all five scenarios) and the clock sits at ``end - 1us``, ``end`` and
``end + 1us``.

    live_gt   alive strictly before the instant   (``field > now``)      (True,  False, False)
    live_gte  alive until the instant is passed   (``field >= now``)     (True,  True,  False)
    due_lte   due AT the instant                  (``field <= now``)     (False, True,  True)
    due_lt    due strictly after the instant      (``field < now``)      (False, False, True)

``liveness(...)`` returns the adapter for one operation: for every check ``(maker, mode, lag)`` it builds a FRESH
persisted tenant (``mk_world``), stores the row with the field at ``end - lag`` (``lag`` is the retention / window the
function subtracts from now), optionally a row of another tenant at the same instant, runs the REAL function at the
three probe clocks and asserts the row is in (or out of) the result exactly as the mode says. Membership of THIS row is
asserted, so rows left by an earlier check of the same table never leak into the verdict.
"""
from datetime import timedelta
from importlib import import_module
from types import SimpleNamespace as NS
from uuid import UUID, uuid4

from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp
from tests.census.scenarios_census_D04 import EDGE

MODES = {"live_gt": (True, False, False), "live_gte": (True, True, False),
         "due_lte": (False, True, True), "due_lt": (False, False, True)}
ZERO = timedelta()


def freeze(patch, at):
    patch.setattr(timezone, "now", lambda: at)


def tenants(world):
    """(own, other): what a maker needs to build a row in a tenant - space, a staff actor, a member, a FK context."""
    from apps.accounts.models import User
    from apps.makerspaces.models import Makerspace

    own = NS(space=world.space, actor=world.actor, member=world.member, world=world,
             ctx={Makerspace: world.space, User: world.actor})
    foreign = world.stranger
    other = NS(space=foreign.space, actor=foreign.actor, member=foreign.actor, world=foreign,
               ctx={Makerspace: foreign.space, User: foreign.actor})
    return own, other


def make(model_path, field, **extra):
    """Maker for ``model_path`` whose ``field`` is stored at ``value``; ``extra`` values may be ``f(tenant, value)``."""
    module, _, name = model_path.rpartition(".")

    def build(tenant, value):
        model = getattr(import_module(module), name)
        values = {column: (given(tenant, value) if callable(given) else given) for column, given in extra.items()}
        columns = {f.name: f for f in model._meta.concrete_fields}
        if "makerspace" in columns and "makerspace" not in values:
            values["makerspace"] = tenant.space
        for column, spec in columns.items():
            if column in values or spec.primary_key or not spec.unique or spec.is_relation:
                continue
            if "Integer" in spec.get_internal_type():
                values[column] = uuid4().int % 2_000_000_000 + 1  # fill() randomises unique text, not unique numbers
        auto = getattr(columns[field], "auto_now", False) or getattr(columns[field], "auto_now_add", False)
        if not auto:
            values[field] = value
        row = fill(model, tenant.ctx, **values)
        return stamp(row, **{field: value}) if auto else row
    return build


def ids(result):
    if result is None or result is False:
        return set()
    if result is True or isinstance(result, (str, UUID)):
        return {result}
    if isinstance(result, int):
        return {result} if result else set()  # a count of 0 / no id is "nothing matched"
    if hasattr(result, "pk"):
        return {result.pk}
    return {getattr(item, "pk", item) for item in result}


def liveness(operation, checks, call, *, scoped=True, flag=False, per_probe=False, expect=None, clock=freeze):
    """Adapter for ``operation``. ``call(invoke, tenant, at, row)`` runs the function; ``flag``: any non-empty result
    means "this row" (a function that returns a token / a count); ``per_probe``: a fresh row for every probe clock
    (a function that CLAIMS the row, so the first success would change the answer for the next probe);
    ``expect(row)``: the identity the function reports for a row (default ``row.pk``)."""
    def exercise(invoke, case, patch):
        end = case.bounds[1]
        for maker, mode, lag in checks:
            own, other = tenants(mk_world(case))
            value = end - (lag() if callable(lag) else lag)
            stored = None if per_probe else maker(own, value)
            if scoped and not per_probe:
                foreign = maker(other, value)
            for at, present in zip((end - EDGE, end, end + EDGE), MODES[mode], strict=True):
                row = maker(own, value) if per_probe else stored
                clock(patch, at)
                from django.core.cache import cache
                cache.clear()  # sweeps take turns (cloud_jobs.rotation keeps a cursor there); each probe starts at the front
                got = ids(call(invoke, own, at, row))
                identity = expect(row) if expect else row.pk
                if flag:
                    got = {identity} if got else set()
                assert (identity in got) is present, (operation, mode, case.name, at)
                if scoped and not per_probe:
                    assert (expect(foreign) if expect else foreign.pk) not in got, (operation, "foreign tenant", at)
    return callable_case(operation, exercise)

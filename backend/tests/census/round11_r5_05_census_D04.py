"""Round 11 lane ``r5`` shard 05 (decision 760): overdue-loan readers, work-queue sweeps and local-day date columns.

* **overdue loans** (``due_at < now`` / ``return_due_at < now`` - STRICT: a loan due exactly now is not yet overdue):
  ``_overdue_requests``, ``_overdue_direct_loans``, ``_overdue_loans`` - built with ``round11_r5_world_census_D04``;
* **due work queues** (``<= now`` - due AT the instant): the legacy return-reminder rows and the Firebase wake queue;
* **local-day date columns** (``next_due <= local today``, ``starts_on <= today <= ends_on``): stocktake discipline and
  the sponsor wall, where the verdict flips at the SPACE's local midnight, not at UTC's.
"""
from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_op_world_census_D04 import ONE_DAY, local_midnight
from tests.census.round11_r5_world_census_D04 import ZERO, freeze, liveness, make
from tests.census.scenarios_census_D04 import EDGE, key

REQUEST = "apps.hardware_requests.models.HardwareRequest"
LOAN = "apps.hardware_requests.self_checkout_models.PublicToolLoan"


def with_update(maker, **columns):
    """Create through ``maker`` then set columns by a queryset UPDATE (status columns carry their own CHECKs)."""
    def build(tenant, value):
        row = maker(tenant, value)
        type(row).objects.filter(pk=row.pk).update(**columns)
        return row
    return build


def _rows(result):
    return {row["reference_id"] for row in result}


def stocktake_discover(case, invoke, patch):
    """``discover``: a count schedule is owed once the SPACE's local day reaches ``next_due``; due time = that local midnight."""
    from apps.operations.models_stocktake_discipline import StocktakeSchedule

    world = mk_world(case)
    start, end = case.bounds
    rows = {days: fill(StocktakeSchedule, world.ctx, makerspace=world.space, name=f"Census {days}", interval_days=7,
                       next_due=case.date + days * ONE_DAY) for days in (-1, 0, 1)}
    for at, owed in ((start - EDGE, (-1,)), (start, (-1, 0)), (end - EDGE, (-1, 0)), (end, (-1, 0, 1))):
        found = {subject.subject: subject for subject in invoke(world.space, at, 10, None)}
        assert set(found) == {f"{rows[days].pk}:{rows[days].next_due}" for days in owed}, at
        for days in owed:
            subject = found[f"{rows[days].pk}:{rows[days].next_due}"]
            assert (subject.kind, subject.due_at) == ("count", local_midnight(case.date + days * ONE_DAY)), (days, at)


def sponsor_wall(case, invoke, patch):
    """``live_sponsors``: a sponsor shows from ``starts_on`` through ``ends_on`` INCLUSIVE, by the space's local day."""
    from apps.payments.donations.models_sponsors import Sponsor

    world = mk_world(case)
    start, end = case.bounds
    kept = fill(Sponsor, world.ctx, makerspace=world.space, show_on_wall=True, ends_on=case.date)
    coming = fill(Sponsor, world.ctx, makerspace=world.space, show_on_wall=True, starts_on=case.date + ONE_DAY)
    always = fill(Sponsor, world.ctx, makerspace=world.space, show_on_wall=True)
    hidden = fill(Sponsor, world.ctx, makerspace=world.space, show_on_wall=False)
    for at, shown in ((start - EDGE, {kept, always}), (start, {kept, always}), (end - EDGE, {kept, always}),
                      (end, {coming, always})):
        freeze(patch, at)
        assert {row.pk for row in invoke(world.space)} == {row.pk for row in shown}, at
        assert hidden.pk not in {row.pk for row in invoke(world.space)}, at


_TABLE = (
    ("operations.accountability", "_overdue_requests", (
        (with_update(make(REQUEST, "return_due_at"), status="issued"), "due_lt", ZERO),),
     lambda invoke, t, at, row: _rows(invoke(t.space.pk, at, 10)), {}),
    ("operations.accountability", "_overdue_direct_loans", (
        (with_update(make(LOAN, "due_at"), status="checked_out"), "due_lt", ZERO),),
     lambda invoke, t, at, row: _rows(invoke(t.space.pk, at, 10)), {}),
    ("operations.accountability", "_overdue_loans", (
        (with_update(make(REQUEST, "return_due_at"), status="issued"), "due_lt", ZERO),
        (with_update(make(LOAN, "due_at"), status="checked_out"), "due_lt", ZERO)),
     lambda invoke, t, at, row: _rows(invoke(t.space.pk, 10)[0]), {}),
    ("hardware_requests.services_return_reminders", "_legacy_rows", (
        (with_update(make(REQUEST, "return_due_at"), status="issued"), "due_lte", ZERO),),
     lambda invoke, t, at, row: invoke(at), {"scoped": False}),
    ("notifications.browser_firebase_delivery", "_pending", (
        (make("apps.notifications.models_browser_firebase.BrowserFirebaseRegistration", "wake_retry_at", active=True,
              wake_pending_seq=1, wake_sent_seq=0), "due_lte", ZERO),),
     lambda invoke, t, at, row: invoke(), {"scoped": False}),
)

CASES = {}
for _module, _name, _checks, _call, _options in _TABLE:
    _operation = key(_module, _name)
    CASES[_operation] = liveness(_operation, _checks, _call, **_options)
for _module, _name, _witness in (("operations.stocktake_discipline", "discover", stocktake_discover),
                                 ("payments.donations.wall", "live_sponsors", sponsor_wall)):
    CASES[key(_module, _name)] = callable_case(key(_module, _name), lambda invoke, scenario, patch, w=_witness:
                                               w(scenario, invoke, patch))
DATABASE_CASES = set(CASES)

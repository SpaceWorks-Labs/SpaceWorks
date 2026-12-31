"""Round 11 round-7 shard 01 (decision 760): event order / payment-window stored-instant rows from ONE table.

Each entry: the real function, the checks ``(maker, mode, lag)`` of ``round11_r5_world_census_D04.liveness`` (the stored
instant sits at the scenario day's END in New York; the clock probes ``end - 1us``, ``end``, ``end + 1us`` - DST
spring/fall, month end, leap end and year end) and how to call it. The operator in each source decides the mode:

* ``pay_window.due``            ``pay_by <= now``                 due AT the instant (``due_lte``), REGISTERED only
* ``due_expiries``              ``hold.expires_at <= now``        due AT the instant; a RELEASED hold is never due
* ``due_reminders``             ``created_at <= now - 24h``       due AT the instant, with the 24 h lag
* ``addons.sold`` / ``passes_sold`` / ``capacity.held_seats``
                                ``hold.expires_at > now``         held strictly BEFORE the instant (``live_gt``); a PAID
                                                                  order counts at every clock (``always``)
"""
from tests.census.round11_r5_world_census_D04 import ZERO, liveness, make
from tests.census.round11_r7_world_census_D04 import addon, event, hold, line, paid_line, series, ticket_type
from tests.census.scenarios_census_D04 import key
from tests.census.round11_r7_world_census_D04 import REMINDER_LAG, held_seat_call, pass_line, addon_line, \
    ticket_line, paid_addon, paid_pass, paid_ticket

REGISTRATION = "apps.events.models.EventRegistration"
ORDER = "apps.events.models.EventOrder"


def _live(tenant, value):
    return event(tenant, value)


def _list(invoke, tenant, at, row):
    return invoke(100)


def _hold_expect(row):
    return row.order_id


_TABLE = (
    ("events.pay_window", "due", (
        (make(REGISTRATION, "pay_by", status="registered", event=_live), "due_lte", ZERO),
        (make(REGISTRATION, "pay_by", status="cancelled", event=_live), "never", ZERO)),
     _list, {"scoped": False}),
    ("events.reminders_payments", "due_expiries", (
        (lambda tenant, value: hold(tenant, value), "due_lte", ZERO),
        (lambda tenant, value: hold(tenant, value, released=True), "never", ZERO),
        (lambda tenant, value: hold(tenant, value, status="paid"), "never", ZERO)),
     _list, {"scoped": False, "expect": _hold_expect}),
    ("events.reminders_payments", "due_reminders", (
        (make(ORDER, "created_at", status="pending", currency="USD", buyer=lambda t, v: t.actor, event=_live),
         "due_lte", REMINDER_LAG),
        (make(ORDER, "created_at", status="paid", currency="USD", buyer=lambda t, v: t.actor, event=_live),
         "never", REMINDER_LAG)),
     _list, {"scoped": False}),
    ("events.addons", "sold", (
        (addon_line, "live_gt", ZERO),
        (paid_addon, "always", ZERO)),
     lambda invoke, t, at, row: invoke(row.addon), {"scoped": False, "flag": True}),
    ("events.passes", "passes_sold", (
        (pass_line, "live_gt", ZERO),
        (paid_pass, "always", ZERO)),
     lambda invoke, t, at, row: invoke(row.pass_type), {"scoped": False, "flag": True}),
    ("events.capacity", "held_seats", (
        (ticket_line, "live_gt", ZERO),
        (paid_ticket, "never", ZERO)),
     held_seat_call, {"scoped": False, "flag": True}),
)

CASES = {}
for _module, _name, _checks, _call, _options in _TABLE:
    _operation = key(_module, _name)
    CASES[_operation] = liveness(_operation, _checks, _call, **_options)
DATABASE_CASES = set(CASES)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/events/addons.py::sold",  # events.addons._live_sales
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)

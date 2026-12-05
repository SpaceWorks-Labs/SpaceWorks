"""Round 11 round-10 shard 01 (decision 832): loans and hardware requests - ONE persisted loan world, many rows.

* report builders over ``HardwareRequest`` / its items group by the space's LOCAL day and clip with ``[start, end)``:
  ``bucketed`` (``round11_r10_world``) stores a row at ``start-1us``, ``start``, ``end-1us``, ``end`` and asserts the day
  labels and the clip (``build_request_funnel`` ``created_at``, ``reports_workflow.build_loan_throughput`` ``created_at``,
  ``build_most_lent`` ``issued_at``); ``build_longest_loans`` clips by ``issued_at`` only
* ``due_back_counts``  the dashboard windows: due today (``max(day start, now) <= due < next local midnight``) and due soon
  (the next three LOCAL days, whose UTC length shifts across DST)
* ``expected_back_on``  the local DATE of the earliest due-back of an open loan, never the UTC date
* ``pickup_reminders.eligible``  a pickup reminder stays deliverable only while ``pickup_until > now``
* ``pickup_reminders.remind_expiring_pickups``  reminded when ``now < pickup_until <= now + 24 h`` (a sweep)
"""
from datetime import datetime, time, timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world, stamp
from tests.census.round11_r10_world_census_D04 import bucketed_case
from tests.census.round11_r5_world_census_D04 import tenants
from tests.census.round11_r8_world_census_D04 import ZERO, effect, liveness, loan, product_of
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
DAY = timedelta(days=1)


def _created(status="pending_approval", **extra):
    def make(tenant, value):
        return stamp(loan(tenant, value, field="created_at", status=status, issued_at=None, **extra), created_at=value)
    return make


def _with_item(row, tenant, quantity=1):
    from apps.hardware_requests.models import HardwareRequestItem
    HardwareRequestItem.objects.create(request=row, product=product_of(tenant), requested_quantity=quantity,
                                       accepted_quantity=quantity, issued_quantity=quantity)
    return row


def _issued_item(tenant, value):
    return _with_item(loan(tenant, value, field="issued_at"), tenant)


def _funnel(result):
    return [(row["period"], row["count"]) for row in result.records
            if row["row_kind"] == "funnel" and row["stage"] == "requested"]


def _throughput(result):
    return [(row["period"], row["request_count"]) for row in result.records]


def _most_lent(result):
    return [(row["period"], row["times_lent"]) for row in result.records]


def longest_loans(invoke, case, patch):
    own = tenants(mk_world(case))[0]
    start, end = case.bounds
    made = {at: loan(tenant=own, value=at, field="issued_at") for at in (start - EDGE, start, end - EDGE, end)}
    got = {row["request_id"] for row in invoke(own.space.pk, date_range=(start, end), actor=own.actor).records}
    assert got == {made[start].pk, made[end - EDGE].pk}, case.name


def _local_midnight(day):
    return datetime.combine(day, time.min, tzinfo=NY)


def due_back(invoke, case, patch):
    own = tenants(mk_world(case))[0]
    now = case.now
    tomorrow = _local_midnight(case.date + DAY)
    horizon = _local_midnight(case.date + 4 * DAY)
    for due in (now - EDGE, now, tomorrow - EDGE, tomorrow, horizon - EDGE, horizon):
        loan(own, due)
    for actor in (None, own.actor):
        assert invoke(actor, own.space, now) == {"due_today_loans": 2, "due_soon_loans": 2}, (case.name, actor)


def expected_back(invoke, case, patch):
    own = tenants(mk_world(case))[0]
    product = product_of(own)
    product.public_show_expected_back, product.available_quantity = True, 0
    product.save(update_fields=["public_show_expected_back", "available_quantity"])
    start, end = case.bounds
    for due, day in ((end - EDGE, case.date), (end, case.date + DAY), (start, case.date), (start - EDGE, case.date - DAY)):
        from apps.hardware_requests.models import HardwareRequest
        HardwareRequest.objects.filter(makerspace=own.space).delete()
        _with_item(loan(own, due), own)
        assert invoke(product, {}) == day, (case.name, due)


def _pickup(tenant, value):
    return loan(tenant, value, field="pickup_until", status="accepted", accepted_at=value - 10 * DAY)


def _eligible(invoke, tenant, at, row):
    from apps.hardware_requests.pickup_reminders import EVENT, _revision
    envelope = NS(makerspace_id=tenant.space.pk, source_id=row.pk, audience="requester", event=EVENT,
                  revision=_revision(row), recipient_id=row.requester_id)
    return [row.pk] if invoke(envelope) else []


def _remind(invoke, tenant, at, row):
    invoke(now=at)


def _reminded(row):
    from apps.integrations.models_contract import NotificationEnvelope
    return NotificationEnvelope.objects.filter(source_kind="hardware.pickup_reminder", source_id=str(row.pk)).exists()


_REQUESTS = "apps.hardware_requests.models.HardwareRequest"
_REMINDS = "hardware_requests.pickup_reminders"
CASES = {
    key("operations.reports_ab_loans", "build_request_funnel"): bucketed_case(
        key("operations.reports_ab_loans", "build_request_funnel"), _created(), _funnel),
    key("operations.reports_workflow", "build_loan_throughput"): bucketed_case(
        key("operations.reports_workflow", "build_loan_throughput"), _created(), _throughput, grains=("month",)),
    key("operations.reports_ab_loans", "build_most_lent"): bucketed_case(
        key("operations.reports_ab_loans", "build_most_lent"), _issued_item, _most_lent),
    key("operations.reports_ab_assets", "build_longest_loans"): callable_case(
        key("operations.reports_ab_assets", "build_longest_loans"), longest_loans),
    key("operations.dashboard_due_back", "due_back_counts"): callable_case(
        key("operations.dashboard_due_back", "due_back_counts"), due_back),
    key("inventory.public_expected_back", "expected_back_on"): callable_case(
        key("inventory.public_expected_back", "expected_back_on"), expected_back),
    key(_REMINDS, "eligible"): liveness(
        key(_REMINDS, "eligible"), ((_pickup, "live_gt", ZERO),), _eligible, scoped=False),
    key(_REMINDS, "remind_expiring_pickups"): liveness(
        key(_REMINDS, "remind_expiring_pickups"),
        ((_pickup, "live_gt", ZERO), (_pickup, "due_lte", -timedelta(hours=24))),
        effect(_remind, lambda row: _reminded(row)), scoped=False, per_probe=True),
}
# the closure ``window`` inside ``due_back_counts`` runs under the same world (its two calls are what is asserted)
CASES[key("operations.dashboard_due_back", "due_back_counts.window")] = CASES[key("operations.dashboard_due_back", "due_back_counts")]
DATABASE_CASES = set(CASES)

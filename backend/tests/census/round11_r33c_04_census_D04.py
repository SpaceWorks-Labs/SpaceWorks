"""Round 33 lane C, shard 04 (decisions 627, 760, 1016): shop cash-up, shop report and online hold; meter window and repair reports.

Shop rows (sales, returns, the cash refund) are made through the real HTTP services and ``approve_case`` of ``tests/shop`` under a frozen clock; maintenance rows through
the ``tests/maintenance`` worlds. Nothing is inserted around an append-only rule: the instant a row carries is the clock the service stamped it with.

* ``services_cash.expected_cash``       a cash refund counts iff ``session.opened_at <= refund.created_at <= until`` (both INCLUSIVE instants)
* ``views_staff_pos.ShopReportView.get``  ``from`` / ``to`` are LOCAL days: a sale at ``end - 1us`` is in day ``D`` and the one at ``end`` in day ``D + 1`` (New York)
* ``checkout._place_online_order``      the order lapses ``desk_hold_hours`` ELAPSED hours after the call
* ``reminders_meters.discover``         usage logged at ``meter_started_at`` counts (``created_at >=``), one microsecond earlier does not
* ``repairs.reports.build_work_orders`` / ``build_technician_workload``  a job is overdue once the LOCAL today passes ``due_on``; ``days_open`` is whole elapsed days
"""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

HOUR, DAY = timedelta(hours=1), timedelta(days=1)


def _shop(case, *features):
    from apps.makerspaces.models import Makerspace
    from tests.shop.helpers import shop_space
    space = shop_space("r33c-" + uuid4().hex[:10], *features)
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    return Makerspace.objects.get(pk=space.pk)


def cash_up(invoke, case, patch):
    from apps.payments.services_refund_decisions import approve_case
    from apps.payments.models import RefundCase
    from apps.shop.models import ShopCashSession, ShopOrder
    from tests.shop.helpers import client, line, payment_for, product, shop_manager
    end = case.bounds[1]
    space = _shop(case, "shop.cash_up", "shop.returns")
    seller = shop_manager(space)
    _row, variant = product(space, seller, price="80.00", stock=3)
    freeze(patch, end - HOUR)
    opened = client(seller).post(f"/api/v1/admin/makerspaces/{space.pk}/shop/cash-sessions/", {"opening_float": "100.00"}, format="json")
    assert opened.status_code == 201, (case.name, opened.status_code, opened.content)
    sale = client(seller).post(f"/api/v1/admin/makerspaces/{space.pk}/shop/pos/sale/", {"lines": [line(variant, 1)], "method": "cash"}, format="json")
    assert sale.status_code == 201, (case.name, sale.status_code, sale.content)
    order = ShopOrder.objects.get(pk=sale.json()["id"])
    returned = client(seller).post(f"/api/v1/admin/shop/orders/{order.pk}/returns/",
                                   {"rows": [{"line_id": order.lines.get().pk, "quantity": 1, "disposition": "restock"}]}, format="json")
    assert returned.status_code in (200, 201), (case.name, returned.status_code, returned.content)
    refund_case = RefundCase.objects.get(payment=payment_for(order))
    freeze(patch, end)  # the refund is stamped ``end``
    approve_case(refund_case, actor=seller, receipt={"method": "cash", "reference": "", "refunded_at": end.isoformat()})
    session_id = opened.json()["id"]

    def check(until, counted, label):
        result = invoke(ShopCashSession.objects.get(pk=session_id), until=until)
        refunds = Decimal("80.00") if counted else Decimal("0")
        assert result == (Decimal("100.00") + Decimal("80.00") - refunds, Decimal("80.00"), refunds), (case.name, label, result)
    for until, counted in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        check(until, counted, ("until", until))
    for opened_at, counted in ((end, True), (end + EDGE, False)):
        ShopCashSession.objects.filter(pk=session_id).update(opened_at=opened_at)
        check(end + HOUR, counted, ("opened_at", opened_at))


def shop_report(invoke, case, patch):
    from django.urls import reverse
    from apps.shop.models import ShopOrder
    from tests.shop.helpers import client, line, product, shop_manager
    end = case.bounds[1]
    space = _shop(case)
    seller = shop_manager(space)
    _row, variant = product(space, seller, price="80.00", stock=5)
    for at in (end - EDGE, end):
        freeze(patch, at)
        sale = client(seller).post(f"/api/v1/admin/makerspaces/{space.pk}/shop/pos/sale/", {"lines": [line(variant, 1)], "method": "cash"}, format="json")
        assert sale.status_code == 201, (case.name, at, sale.status_code, sale.content)
    assert ShopOrder.objects.filter(makerspace=space).count() == 2
    url = reverse("admin-shop-report", kwargs={"makerspace_id": space.pk})
    for day, label in ((case.date, "first local day"), (case.date + DAY, "next local day")):
        response = client(seller).get(url, {"from": day.isoformat(), "to": day.isoformat()})
        assert response.status_code == 200, (case.name, label, response.status_code, response.content)
        report, = response.json()["by_currency"]
        totals = report["totals"]
        assert (totals["orders"], Decimal(totals["sales"])) == (1, Decimal("80.00")), (case.name, label, totals)


def online_hold(invoke, case, patch):
    from apps.shop.models import ShopOrder, ShopSettings
    from tests.shop.helpers import client, line, manager, member, product
    end = case.bounds[1]
    space = _shop(case, "shop.online")
    _row, variant = product(space, manager(space), price="250.00", stock=5)
    buyer = member(space)
    hours = ShopSettings.for_makerspace(space).desk_hold_hours
    base = f"/api/v1/public/m/{space.slug}/shop/"
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        quote = client(buyer).post(base + "quote/", {"lines": [line(variant)]}, format="json")
        assert quote.status_code == 200, (case.name, at, quote.status_code, quote.content)
        placed = client(buyer).post(base + "orders/", {"lines": [line(variant)], "quote_digest": quote.json()["digest"]}, format="json")
        assert placed.status_code == 201, (case.name, at, placed.status_code, placed.content)
        order = ShopOrder.objects.get(pk=placed.json()["order"]["id"])
        assert order.expires_at == at + timedelta(hours=hours), (case.name, at, order.expires_at)


def meter_window(invoke, case, patch):
    from decimal import Decimal
    from django.utils import timezone
    from apps.machines.models import MachineUsageEntry
    from apps.maintenance import services
    from apps.maintenance.models import MaintenanceSchedule
    from tests.maintenance.helpers import make_machine_setup
    end = case.bounds[1]
    space, actor, machine, _ = make_machine_setup("r33c-m-" + uuid4().hex[:8])
    space.enabled_features = sorted(set(space.enabled_features) | {"maintenance.meters", "maintenance.reminders"})
    space.save(update_fields=["enabled_features"])
    schedule = services.create_schedule(machine, actor=actor, description="Lubricate", interval_days=30,
                                        next_due=timezone.localdate() + 30 * DAY, trigger="usage", usage_hours=Decimal("2"))
    MaintenanceSchedule.objects.filter(pk=schedule.pk).update(meter_started_at=end)
    schedule = MaintenanceSchedule.objects.get(pk=schedule.pk)
    for at, announced in ((end - EDGE, False), (end, True)):
        freeze(patch, at)
        MachineUsageEntry.objects.create(machine=machine, hours=Decimal("2"))
        found = [subject.subject for subject in invoke(space, at, 10, ZoneInfo("America/New_York"))]
        assert bool(found) is announced, (case.name, at, found)  # this space holds ONE meter schedule


def _repairs(case):
    from apps.maintenance.models import IssueAssignment, IssueReport, WorkOrder
    from apps.makerspaces.models import Makerspace
    from tests.maintenance.l16_helpers import world
    w = world("r33c")
    Makerspace.objects.filter(pk=w.space.pk).update(timezone="America/New_York")
    end = case.bounds[1]
    order = WorkOrder.objects.create(makerspace=w.space, subject_type="machine", machine=w.machine, title="Swap tube", due_on=case.date)
    WorkOrder.objects.filter(pk=order.pk).update(created_at=end - DAY)
    issue = IssueReport.objects.create(makerspace=w.space, area="machines", subject_type="machine", machine=w.machine, source="staff",
                                       title="Tube dead", description="No beam", state="assigned", work_order=order)
    IssueAssignment.objects.create(issue=issue, person=w.manager)
    return w, order, end


def work_orders(invoke, case, patch):
    w, order, end = _repairs(case)
    for at, overdue, days_open in ((end - EDGE, False, 0), (end, True, 1), (end + EDGE, True, 1)):
        freeze(patch, at)
        rows = {row["work_order_id"]: row for row in invoke(w.space.pk, actor=w.manager).records}
        assert (rows[order.pk]["overdue"], rows[order.pk]["days_open"]) == (overdue, days_open), (case.name, at, rows[order.pk])


def workload(invoke, case, patch):
    w, order, end = _repairs(case)
    for at, overdue in ((end - EDGE, 0), (end, 1), (end + EDGE, 1)):
        freeze(patch, at)
        records = invoke(w.space.pk, actor=w.manager).records
        assert len(records) == 1 and (records[0]["open_jobs"], records[0]["overdue"]) == (1, overdue), (case.name, at, records)


_K = (("shop.services_cash", "expected_cash", cash_up), ("shop.views_staff_pos", "ShopReportView.get", shop_report),
      ("shop.checkout", "_place_online_order", online_hold), ("maintenance.reminders_meters", "discover", meter_window),
      ("maintenance.repairs.reports", "build_work_orders", work_orders), ("maintenance.repairs.reports", "build_technician_workload", workload))
CASES = {key(module, name): callable_case(key(module, name), fn) for module, name, fn in _K}
# Shop rows are made through HTTP: autocommit, so no source-gate advisory lock is held when the census HTTP guard looks.
TRANSACTIONAL_CASES = frozenset(key(m, n) for m, n, _f in _K[:3])
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)

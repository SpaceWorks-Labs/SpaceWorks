"""Real creator census and UTC month boundary, including the control admission fence."""
import ast
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.managed_hosting.extra_quota_counters import COUNTERS, month_start
from apps.makerspaces.limit_modules import KEY_MODULE
from apps.operations import stocktake_discipline
from apps.operations.models import StocktakeSchedule, StocktakeSession
from tests.limits_0120.admin_capacity_helpers_cx7 import bound_form
from tests.modules.switch_matrix_object_helpers import object_world, response_pair, rolled_back
from tests.operations.route_support_cx11b_g4 import snapshot
from tests.r2_superadmin_local.helpers import superadmin
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_stocktake, pytest.mark.area_inventory]
APPS = Path(__file__).resolve().parents[2] / "apps"


def dispatch_scheduled(space, schedule):
    now, tz = timezone.now(), ZoneInfo(space.timezone)
    reminder = SimpleNamespace(subject=f"{schedule.pk}:{schedule.next_due}")
    message = stocktake_discipline.build(space, reminder, now, tz)
    return stocktake_discipline.dispatch(space, reminder, message, now, tz)


def creators():
    found = set()
    for path in (APPS / "operations").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            for call in ast.walk(node):
                if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr in {
                        "create", "bulk_create", "get_or_create", "update_or_create"}:
                    if ast.unparse(call.func.value).startswith("StocktakeSession.objects"):
                        found.add((path.name, node.name))
    return found


def test_stocktake_creator_and_quota_registry_census_has_no_unassigned_operation():
    assert creators() == {("services_stocktake_workflow.py", "create_stocktake"), ("stocktake_discipline.py", "dispatch")}
    assert set(admin.site._registry[StocktakeSession].readonly_fields) == {
        field.name for field in StocktakeSession._meta.fields
    }
    assert {key for key, module in KEY_MODULE.items() if module == "stocktake"} == {
        "stocktake_sessions_monthly", "shelf_checks_monthly"}
    # Device shelf walks have their own three-transport quota and race matrix;
    # they create ShelfCheck, never a StocktakeSession.
    from tests.inventory.test_satellite_creator_quotas_cx7_p4a import KEYS
    assert "shelf_checks_monthly" in KEYS
    assert "stocktake_sessions_monthly" in COUNTERS


@pytest.mark.parametrize("creator", ["manual_web", "manual_native", "scheduled", "control"])
@pytest.mark.parametrize("maximum", [0, 1])
def test_each_creator_shares_the_real_monthly_counter_and_refuses_without_writes(creator, maximum, settings):
    settings.MANAGED_PLANS_ENABLED = False
    space, client, _ = object_world(creator == "manual_native")
    space.timezone = "Pacific/Kiritimati"  # Local month must not shift the quota's UTC boundary.
    space.resource_limit_overrides = {"stocktake_sessions_monthly": maximum}
    space.save(update_fields=["timezone", "resource_limit_overrides"])
    # The shared world contains one session. Put it just before the UTC month;
    # cancelled rows AT the boundary and foreign rows are checked separately.
    StocktakeSession.objects.filter(makerspace=space).update(started_at=month_start() - timedelta(microseconds=1))
    other = make_space("r3a-stock-quota-other")
    StocktakeSession.objects.create(makerspace=other)
    assert COUNTERS["stocktake_sessions_monthly"](space) == 0
    schedule = StocktakeSchedule.objects.create(makerspace=space, name="Scheduled", interval_days=30,
                                               next_due=timezone.localdate() - timedelta(days=1))
    root = superadmin("r3a-stock-quota-root")

    def attempt(index, admitted):
        audits = AuditLog.objects.count()
        before = snapshot()
        before_schedules = list(StocktakeSchedule.objects.order_by("pk").values())
        if creator.startswith("manual"):
            response = client.post(reverse("stocktakes", args=[space.pk]), {"notes": "Manual " + str(index)}, format="json")
            assert response_pair(response) == ((201, None) if admitted else (409, "stocktake_sessions_monthly_quota_reached"))
        elif creator == "scheduled":
            previous_due = schedule.next_due
            result = dispatch_scheduled(space, schedule)
            if not admitted:
                assert result.scheduled is False
                audit = AuditLog.objects.get(makerspace=space, action="stocktake.schedule_skipped", target_id=str(schedule.pk))
                schedule.refresh_from_db()
                assert schedule.next_due > previous_due
                assert audit.meta == {"reason": "stocktake_sessions_monthly_quota_reached",
                                      "due": previous_due.isoformat(), "next_due": schedule.next_due.isoformat()}
        else:
            row = StocktakeSession(makerspace=space, started_by=root, notes="Control " + str(index))
            _, model_admin, request, _ = bound_form(row, root)
            assert model_admin.has_add_permission(request) is False
            request.method = "GET"
            with pytest.raises(PermissionDenied):
                model_admin.add_view(request)
        if not admitted:
            after = snapshot()
            if creator == "scheduled":
                assert AuditLog.objects.count() == audits + 1
                expected_schedules = [
                    {**row, "next_due": schedule.next_due} if row["id"] == schedule.pk else row
                    for row in before_schedules
                ]
                assert list(StocktakeSchedule.objects.order_by("pk").values()) == expected_schedules
                for model in (StocktakeSchedule, AuditLog):
                    before.pop(model._meta.label)
                    after.pop(model._meta.label)
            assert after == before
        elif creator != "control":
            assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == [
                "stocktake.scheduled" if creator == "scheduled" else "stocktake.created"]

    if creator == "control":
        attempt(0, False)
        assert COUNTERS["stocktake_sessions_monthly"](space) == 0
        return
    if maximum:
        attempt(0, True)
        assert COUNTERS["stocktake_sessions_monthly"](space) == maximum
        # A different schedule is a new creation. Replaying an already consumed
        # due subject is separately proven inert by the existing CX7 test.
        if creator == "scheduled":
            schedule = StocktakeSchedule.objects.create(makerspace=space, name="Second", interval_days=30,
                                                       next_due=timezone.localdate() - timedelta(days=1))
    attempt(1, False)
    assert COUNTERS["stocktake_sessions_monthly"](space) == maximum


def test_monthly_counter_counts_every_status_at_utc_boundary_and_ignores_old_and_foreign():
    space, _, _ = object_world(False)
    start = month_start()
    StocktakeSession.objects.filter(makerspace=space).update(started_at=start - timedelta(microseconds=1))
    other = make_space("r3a-stock-utc-other")
    StocktakeSession.objects.create(makerspace=other)
    for status in StocktakeSession.Status.values:
        with rolled_back():
            row = StocktakeSession.objects.create(makerspace=space, status=status)
            StocktakeSession.objects.filter(pk=row.pk).update(started_at=start)
            assert COUNTERS["stocktake_sessions_monthly"](space) == 1
            StocktakeSession.objects.filter(pk=row.pk).update(started_at=start - timedelta(microseconds=1))
            assert COUNTERS["stocktake_sessions_monthly"](space) == 0

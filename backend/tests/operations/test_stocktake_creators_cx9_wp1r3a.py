"""Every census-discovered manual/scheduled/control pair at the last monthly slot."""
from itertools import combinations_with_replacement
from threading import Barrier

import pytest
from tests.support.concurrency import _BoundedThreadPoolExecutor as ThreadPoolExecutor
from django.db import close_old_connections, connection, connections
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.managed_hosting.extra_quotas import ExtraQuotaReached
from apps.operations.models import StocktakeSchedule, StocktakeSession
from tests.accounts.reauth_helpers import force_recent_control_login
from tests.limits_0120.admin_capacity_helpers_cx7 import bound_form
from tests.modules.switch_matrix_object_helpers import object_world
from tests.operations.test_scheduled_stocktake_quota_cx7 import dispatch
from tests.operations.test_stocktake_quota_cx9_wp1r3a import creators
from tests.r2_superadmin_local.helpers import superadmin

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_stocktake, pytest.mark.area_inventory]
CREATORS = {("services_stocktake_workflow.py", "create_stocktake"): "manual",
            ("stocktake_discipline.py", "dispatch"): "scheduled"}
KINDS = (*sorted(CREATORS.values()), "control")


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("kinds", tuple(combinations_with_replacement(KINDS, 2)))
def test_every_real_creator_pair_admits_one_and_preserves_the_losing_schedule(kinds, native, client, settings):
    assert creators() == set(CREATORS)
    assert connection.vendor == "postgresql", "This proof requires the production row-lock semantics"
    settings.MANAGED_PLANS_ENABLED = False
    space, manual, _ = object_world(native)
    # The retained fixture session is not a usage row for this race.
    from datetime import timedelta
    from apps.managed_hosting.extra_quota_counters import month_start
    StocktakeSession.objects.filter(makerspace=space).update(started_at=month_start() - timedelta(seconds=1))
    space.resource_limit_overrides = {"stocktake_sessions_monthly": 1}
    space.save(update_fields=["resource_limit_overrides"])
    schedules = [StocktakeSchedule.objects.create(makerspace=space, name="Schedule " + str(index),
                 interval_days=30, next_due=timezone.localdate()) for index in range(2)]
    root = superadmin("r3a-stocktake-pair-root")
    force_recent_control_login(client, root)
    forms = [bound_form(StocktakeSession(makerspace=space, started_by=root, notes="Control " + str(index)), root)[3]
             for index in range(2)]
    before_audits = set(AuditLog.objects.values_list("pk", flat=True))
    barrier = Barrier(2)

    def create(index):
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")
            # Separate client objects retain the real credentials established
            # before contention, including MFA and control reauthentication.
            from rest_framework.test import APIClient
            caller = APIClient() if kinds[index] == "manual" else Client()
            if kinds[index] == "manual":
                caller.credentials(**manual._credentials)
                caller.cookies = manual.cookies.copy()
                if not native:
                    caller.force_authenticate(user=manual.handler._force_user, token=manual.handler._force_token)
            else:
                caller.cookies = client.cookies.copy()
            barrier.wait(timeout=15)
            if kinds[index] == "scheduled":
                try:
                    dispatch(space, schedules[index])
                except ExtraQuotaReached as exc:
                    return exc.status_code, str(exc.detail["code"])
                return 201, None
            if kinds[index] == "manual":
                response = caller.post(reverse("stocktakes", args=[space.pk]), {"notes": "Manual " + str(index)}, format="json")
                return response.status_code, str(response.data["code"]) if "code" in response.data else None
            response = caller.post(reverse("admin:operations_stocktakesession_add"), {
                **forms[index], "_save": "Save", "lines-TOTAL_FORMS": "0", "lines-INITIAL_FORMS": "0",
                "lines-MIN_NUM_FORMS": "0", "lines-MAX_NUM_FORMS": "1000"})
            if response.status_code == 200:
                errors = response.context["adminform"].form.non_field_errors().as_data()
                assert len(errors) == 1
                return response.status_code, errors[0].code
            return response.status_code, None
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(create, index) for index in range(2)]
        results = [future.result(timeout=30) for future in futures]
    winners = [index for index, result in enumerate(results) if result == (302 if kinds[index] == "control" else 201, None)]
    assert len(winners) == 1, (kinds, results)
    loser = 1 - winners[0]
    assert results[loser] == (200 if kinds[loser] == "control" else 409, "stocktake_sessions_monthly_quota_reached")
    assert StocktakeSession.objects.filter(makerspace=space, started_at__gte=month_start()).count() == 1
    for index, schedule in enumerate(schedules):
        schedule.refresh_from_db()
        assert (schedule.next_due > timezone.localdate()) is (index == winners[0] and kinds[index] == "scheduled")
    intended = list(AuditLog.objects.exclude(pk__in=before_audits).filter(
        action__in=["stocktake.created", "stocktake.scheduled"]).values_list("action", flat=True))
    assert intended == ([] if kinds[winners[0]] == "control" else [
        "stocktake.created" if kinds[winners[0]] == "manual" else "stocktake.scheduled"])

"""line-platform-02-r2 P2-F6 (decision 2035): a plan edit checks EVERY space on the plan, not the first 50."""
import pytest

from apps.managed_hosting import plan_overlimit
from apps.managed_hosting.models import HostingPlan, SpacePlanAssignment
from apps.makerspaces.models import Makerspace

from .helpers import api, superadmin

pytestmark = pytest.mark.django_db
PLATFORM = "/api/v1/admin/platform"


@pytest.fixture
def plan_with(settings, monkeypatch):
    settings.MANAGED_PLANS_ENABLED = True

    def build(count, over):
        plan = HostingPlan.objects.create(key="wide", name="Wide", limits={"members": 5})
        spaces = Makerspace.objects.bulk_create(
            [Makerspace(name=f"Wide {index}", slug=f"wide-{index:03d}") for index in range(count)])
        SpacePlanAssignment.objects.bulk_create([SpacePlanAssignment(makerspace=space, plan=plan) for space in spaces])
        over_ids = {space.pk for space in over(spaces)}
        monkeypatch.setattr(plan_overlimit, "plan_usage", lambda space: {"resources": [{
            "key": "members", "label": "Members", "unit": "count", "limit": 1,
            "used": 2 if space.pk in over_ids else 0}]})
        monkeypatch.setattr(plan_overlimit, "disallowed_modules", lambda *args: [])
        return plan, spaces

    return build


def _patch(plan):
    response = api(superadmin()).patch(f"{PLATFORM}/hosting-plans/{plan.pk}", {"limits": {"members": 1}},
                                       format="json")
    assert response.status_code == 200, response.content
    return response.json()


def test_the_only_space_over_the_limit_past_the_first_fifty_is_reported(plan_with):
    plan, spaces = plan_with(51, lambda spaces: spaces[-1:])
    body = _patch(plan)
    assert [row["makerspace_id"] for row in body["over_limit"]] == [spaces[-1].pk]
    assert (body["over_limit_total"], body["checked"]) == (1, 51)


def test_sixty_spaces_over_return_fifty_rows_and_the_true_total(plan_with):
    plan, spaces = plan_with(60, lambda spaces: spaces)
    body = _patch(plan)
    assert [row["makerspace_id"] for row in body["over_limit"]] == [space.pk for space in spaces[:50]]
    assert (body["over_limit_total"], body["checked"]) == (60, 60)


def test_a_rename_reports_zero_totals(plan_with):
    plan, _ = plan_with(2, lambda spaces: spaces)
    response = api(superadmin()).patch(f"{PLATFORM}/hosting-plans/{plan.pk}", {"name": "Renamed"}, format="json")
    assert response.status_code == 200
    assert {key: response.json()[key] for key in ("over_limit", "over_limit_total", "checked")} == {
        "over_limit": [], "over_limit_total": 0, "checked": 0}

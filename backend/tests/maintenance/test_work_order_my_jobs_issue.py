"""Review F3 of decision 2441: an issue's order stays in My jobs for staff who cannot see that issue."""
import pytest

from apps.maintenance.repairs import services_issues
from apps.operations.dashboard_attention import build_attention
from tests.maintenance.l16_helpers import in_house, world
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def _on_issue(slug, who):
    w = world(slug)
    person = getattr(w, who)
    issue = services_issues.open_issue(w.manager, w.space, subject_type="machine", subject=w.machine, title="Lens")
    services_issues.assign(w.manager, issue, contact=in_house(w, person))
    return w, person, issue


def _seen(w, person):
    api = authenticated_client(person)
    jobs = api.get(f"/api/v1/admin/makerspaces/{w.space.pk}/work-orders?assignee=me").json()["results"]
    items = {row["key"]: row["count"] for area in build_attention(person, w.space)["areas"] for row in area["items"]}
    return [row["id"] for row in jobs], items.get("my_work_orders", 0)


def test_the_order_lists_and_counts_when_its_issue_is_not_theirs_to_see():
    w, person, issue = _on_issue("wo-issue-hidden", "im")

    assert _seen(w, person) == ([issue.work_order_id], 1)


def test_a_technician_who_sees_the_issue_gets_no_second_row_for_its_order():
    w, person, _issue = _on_issue("wo-issue-seen", "tech")

    assert _seen(w, person) == ([], 0)

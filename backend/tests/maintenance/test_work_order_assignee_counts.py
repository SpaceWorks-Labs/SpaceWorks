"""Decision 2441: the dashboard count and the repair report include the assignee's own orders, and only those."""
import pytest

from apps.accounts.models import User
from apps.maintenance.repairs.report_scope import visible_work_orders
from apps.operations.dashboard_attention import build_attention
from tests.maintenance.test_work_order_assignee_access import NO_REACH, _list, _order, _setup
from tests.return_helpers import authenticated_client, make_member

pytestmark = pytest.mark.django_db


def _items(w, person):
    response = authenticated_client(person).get(f"/api/v1/admin/makerspace/{w.space.pk}/dashboard/attention")
    assert response.status_code == 200, response.content
    return {row["key"]: row for area in response.json()["areas"] for row in area["items"]}


def _report(w, person):
    return set(visible_work_orders(User.objects.get(pk=person.pk), w.space).values_list("pk", flat=True))


@pytest.mark.parametrize("role", [*NO_REACH, "technician"])
def test_count_list_and_report_name_the_assignees_own_order_only(role):
    w, person, mine, other = _setup(f"wo-count-{role}", role)
    colleague = make_member(f"wo-colleague-{w.space.pk}", w.space, role)
    _order(w, "Theirs", colleague)

    count = _items(w, person)["my_work_orders"]

    assert count["count"] == len(_list(w, person, "?assignee=me&status=open,in_progress,on_hold").json()["results"]) == 1
    assert count["link"] == {"tab": "repairs", "filters": {"rp_view": "mine"}}
    assert mine.pk in _report(w, person)
    assert other.pk not in _report(w, person)
    assert len(_report(w, person)) == 1


def test_the_count_follows_the_list_when_the_order_cannot_be_seen():
    w, person, _mine, _other = _setup("wo-count-off")
    person.access_status = User.AccessStatus.RESTRICTED
    person.save(update_fields=["access_status"])

    attention = build_attention(User.objects.get(pk=person.pk), w.space)
    assert "my_work_orders" not in {row["key"] for area in attention["areas"] for row in area["items"]}
    assert _report(w, person) == set()


def test_a_person_with_no_order_gets_no_extra_dashboard_row():
    w, _person, _mine, _other = _setup("wo-count-none")

    assert "my_work_orders" not in _items(w, w.staff)

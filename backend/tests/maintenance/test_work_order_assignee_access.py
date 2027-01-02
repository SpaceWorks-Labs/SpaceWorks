"""Decision 2441: the person a work order is assigned to sees and works that order, and only that one."""
import pytest

from apps.accounts.models import User
from apps.maintenance.models import MaintenanceLog, WorkOrder
from apps.maintenance.views_work_orders import visible
from apps.maintenance.work_orders import assign, create_work_order
from apps.makerspaces.models import MakerspaceMembership
from tests.machines.test_work_orders import maintained
from tests.return_helpers import authenticated_client, make_member, make_space

pytestmark = pytest.mark.django_db

# Staff whose own rights do not reach this machine: no machine right at all, or no machine type linked.
NO_REACH = ("inventory_manager", "machine_manager")


def _order(w, title, assignee=None):
    order = create_work_order(w.staff, w.space, subject_type="machine", subject=w.machines[0], title=title)
    return assign(w.staff, order, assignee) if assignee else order


def _setup(slug, role="inventory_manager"):
    w = maintained(slug)
    person = make_member(f"{slug}-{w.space.pk}", w.space, role)
    return w, person, _order(w, "Mine", person), _order(w, "Another on the same machine")


def _list(w, person, query=""):
    return authenticated_client(person).get(f"/api/v1/admin/makerspaces/{w.space.pk}/work-orders{query}")


def _ids(response):
    assert response.status_code == 200, response.content
    return {row["id"] for row in response.json()["results"]}


def _move(person, order, status="in_progress"):
    return authenticated_client(person).post(
        f"/api/v1/admin/work-orders/{order.pk}/status", {"status": status}, format="json")


def _refused(w, person, order):
    """Nothing of the order reaches them: not the list, the rows behind counts and search, or an action."""
    response = _list(w, person)
    assert response.status_code in {403, 404} or order.pk not in _ids(response)
    person = User.objects.get(pk=person.pk)
    assert not visible(person, w.space).filter(pk=order.pk).exists()
    assert _move(person, order).status_code in {401, 403, 404}
    order.refresh_from_db()
    assert order.status == "open"


@pytest.mark.parametrize("role", NO_REACH)
def test_the_assignee_lists_counts_and_works_that_order_only(role):
    w, person, mine, other = _setup(f"wo-assignee-{role}", role)

    for query in ("", "?assignee=me", f"?machine={w.machines[0].pk}"):
        response = _list(w, person, query)
        assert _ids(response) == {mine.pk}
        assert response.json()["status_counts"]["open"] == 1
    assert _ids(_list(w, person, f"?id={other.pk}")) == set()

    assert _move(person, other).status_code in {403, 404}
    assert _move(person, mine).status_code == 200
    done = _move(person, mine, "done")

    assert done.status_code == 200, done.content
    assert MaintenanceLog.objects.filter(pk=done.json()["log_id"], machine=w.machines[0], performed_by=person).exists()
    other.refresh_from_db()
    assert other.status == "open"


def test_the_assignee_gets_no_right_on_the_machine_or_to_open_orders():
    w, person, _mine, _other = _setup("wo-assignee-narrow")
    client = authenticated_client(person)

    opened = client.post(f"/api/v1/admin/makerspaces/{w.space.pk}/work-orders",
                         {"subject_type": "machine", "subject_id": w.machines[0].pk, "title": "New"}, format="json")
    assert opened.status_code in {403, 404}
    assert client.get(f"/api/v1/admin/machines/{w.machines[0].pk}").status_code in {403, 404}


def test_access_ends_when_the_order_is_given_to_someone_else_or_to_nobody():
    w, person, mine, _other = _setup("wo-assignee-off")
    assert _ids(_list(w, person)) == {mine.pk}

    assign(w.staff, mine, None)

    _refused(w, person, mine)


@pytest.mark.parametrize("status", [User.AccessStatus.SUSPENDED, User.AccessStatus.RESTRICTED])
def test_a_suspended_or_restricted_assignee_gets_nothing(status):
    w, person, mine, _other = _setup(f"wo-assignee-{status}")
    person.access_status = status
    person.save(update_fields=["access_status"])

    _refused(w, person, mine)


def test_a_revoked_staff_role_ends_the_assignees_access():
    w, person, mine, _other = _setup("wo-assignee-revoked")
    MakerspaceMembership.staff_tracks.filter(user=person).update(status="revoked")

    _refused(w, person, mine)


def test_an_assignment_in_another_space_counts_for_nothing():
    w, _person, mine, _other = _setup("wo-assignee-tenant")
    foreign = make_member("wo-foreign", make_space(f"{w.space.slug}-other"), "inventory_manager")
    WorkOrder.objects.filter(pk=mine.pk).update(assignee=foreign)  # the service refuses this; prove reads do too

    _refused(w, foreign, mine)


@pytest.mark.parametrize("field,key", [("enabled_features", "machines.maintenance"), ("enabled_modules", "machines")])
def test_the_switched_off_module_hides_the_order_and_refuses_the_action(field, key):
    w, person, mine, _other = _setup(f"wo-assignee-{field}")
    setattr(w.space, field, [value for value in getattr(w.space, field) if value != key])
    w.space.save(update_fields=[field])

    response = _list(w, person)
    assert response.status_code in {403, 404} or _ids(response) == set()
    assert _move(person, mine).status_code in {403, 404, 409}
    mine.refresh_from_db()
    assert mine.status == "open"


def test_a_restricted_technician_keeps_the_assigned_order_as_before():
    w = maintained("wo-assignee-tech")
    person = make_member(f"wo-assignee-tech-{w.space.pk}", w.space, "technician")
    mine = _order(w, "Mine", person)
    person.access_status = User.AccessStatus.RESTRICTED
    person.save(update_fields=["access_status"])

    assert visible(User.objects.get(pk=person.pk), w.space).filter(pk=mine.pk).exists()


def test_the_my_jobs_list_names_the_steps_the_server_accepts():
    w, person, mine, _other = _setup("wo-assignee-moves")

    def moves(query="?assignee=me"):
        return {row["id"]: row["my_moves"] for row in _list(w, person, query).json()["results"]}

    assert moves() == {mine.pk: ["cancelled", "in_progress", "on_hold"]}
    assert moves("") == {mine.pk: None}
    assert _move(person, mine).status_code == 200
    assert moves() == {mine.pk: ["cancelled", "done", "on_hold"]}
    w.machines[0].is_active = False
    w.machines[0].save(update_fields=["is_active"])
    assert moves() == {mine.pk: ["cancelled", "on_hold"]}
    assert _move(person, mine, "done").status_code >= 400
    assert _move(person, mine, "on_hold").status_code == 200

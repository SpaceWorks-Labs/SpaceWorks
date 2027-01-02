"""A person who holds only a staff-track row (no member row) can be a machine operator.

One account per person (#66): converted staff and granted staff hold no community row, and the
default membership manager hides the staff one, so the operator tier refused them outright.
"""
import pytest

from apps.accounts.models import User
from apps.machines import access
from apps.machines.access_bulk import capabilities_for_machines
from apps.machines.models import Machine, MachineOperator
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_membership
from tests.machines.eta_helpers import world
from tests.return_helpers import authenticated_client, make_member, make_space, make_user

pytestmark = pytest.mark.django_db


def _staff_only(w, name="op"):
    """Inventory Manager: staff here, with no machine action of their own."""
    person = make_member(f"{name}-{w.space.slug}", w.space, "inventory_manager")
    assert not MakerspaceMembership.objects.filter(user=person).exists()
    assert MakerspaceMembership.staff_tracks.filter(user=person, makerspace=w.space, status="active").exists()
    return person


def _visible(person):
    return set(access.scope_machines_for_actor(person, Machine.objects.all()).values_list("pk", flat=True))


def test_a_staff_only_person_is_assigned_and_holds_exactly_the_operator_level():
    w = world("op-staff")
    machine, other = w.machines
    person = _staff_only(w)
    assert access.operator_level(person, machine) is None and machine.pk not in _visible(person)

    response = authenticated_client(w.staff).post(
        f"/api/v1/admin/machines/{machine.pk}/operators",
        {"user_id": person.pk, "access_level": "operate"}, format="json")

    assert response.status_code == 201, response.content
    assert access.operator_level(person, machine) == "operate"
    assert access.operator_level(person, other) is None
    assert _visible(person) == {machine.pk}
    assert access.can_see_machines(person, w.space.pk)
    assert access.can_operate_machine(person, machine)
    assert not access.can_manage_machine(person, machine)
    assert not access.can_delegate_operators(person, machine)
    row = capabilities_for_machines(person, [machine, other])
    assert row[machine.pk]["can_operate"] and not row[machine.pk]["can_edit"]
    assert not row[other.pk]["can_operate"]


def test_the_assignment_is_inert_once_the_staff_row_is_revoked():
    w = world("op-revoked")
    machine = w.machines[0]
    person = _staff_only(w)
    MachineOperator.objects.create(machine=machine, user=person, access_level="full")
    assert access.operator_level(person, machine) == "full"

    MakerspaceMembership.staff_tracks.filter(user=person, makerspace=w.space).update(status="revoked")

    assert access.operator_level(person, machine) is None
    assert machine.pk not in _visible(person)
    assert not access.can_see_machines(person, w.space.pk)
    assert not access.can_operate_machine(person, machine)


def test_staff_of_another_space_and_an_outsider_stay_refused():
    w = world("op-foreign")
    machine = w.machines[0]
    elsewhere = make_space(f"{w.space.slug}-other")
    foreign = make_member(f"foreign-{w.space.slug}", elsewhere, "inventory_manager")
    for person in (foreign, make_user(f"outsider-{w.space.slug}")):
        MachineOperator.objects.create(machine=machine, user=person, access_level="full")
        assert access.operator_level(person, machine) is None
        assert machine.pk not in _visible(person)
        assert not access.can_hold_operator(person, w.space.pk)


def _candidates(w, actor=None):
    response = authenticated_client(actor or w.staff).get(
        f"/api/v1/admin/machines/{w.machines[0].pk}/operator-candidates")
    assert response.status_code == 200, response.content
    return response.json()


def test_the_picker_offers_exactly_the_people_who_can_be_assigned():
    w = world("op-picker")
    elsewhere = make_space(f"{w.space.slug}-other")
    staff_only = _staff_only(w)
    both = _staff_only(w, "both")
    make_membership(both, w.space)
    ended = _staff_only(w, "ended")  # no longer a member, still staff
    make_membership(ended, w.space)
    MakerspaceMembership.objects.filter(user=ended).update(status="revoked")
    revoked = _staff_only(w, "revoked")
    MakerspaceMembership.staff_tracks.filter(user=revoked).update(status="revoked")
    suspended = _staff_only(w, "suspended")
    suspended.access_status = User.AccessStatus.SUSPENDED
    suspended.save(update_fields=["access_status"])
    foreign = make_member(f"foreign-{w.space.slug}", elsewhere, "inventory_manager")

    rows = _candidates(w)

    offered = [row["user_id"] for row in rows]
    assert len(offered) == len(set(offered))
    assert {staff_only.pk, both.pk, ended.pk} <= set(offered)
    assert all(set(row) == {"user_id", "username", "display_name"} for row in rows)
    for person in (w.staff, staff_only, both, ended, revoked, suspended, foreign):
        assert (person.pk in offered) is access.can_hold_operator(person, w.space.pk), person.username
    assert not {revoked.pk, suspended.pk, foreign.pk} & set(offered)

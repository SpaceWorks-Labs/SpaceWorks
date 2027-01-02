import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.machines.models import Machine, MachineOperator, MachineType
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.makerspaces.module_install import install_module
from tests.accounts.account_factories import make_membership, make_staff
from tests.admin_api.test_member_scope_b15_machines import _lab
from tests.rbac_f6_helpers import community_member
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def test_usage_picker_excludes_staff_revoked_and_foreign_memberships():
    space = Makerspace.objects.create(name="Usage", slug="recon-picker")
    other = Makerspace.objects.create(name="Other", slug="recon-picker-other")
    install_module(space, "machines")
    kind = MachineType.objects.create(makerspace=space, name="Usage type", slug="recon-picker-type")
    machine = Machine.objects.create(makerspace=space, machine_type=kind, name="Usage machine")
    member = User.objects.create_user(username="recon-picker-member", email="same@example.test")
    staff = make_staff(space, username="recon-picker-staff", email="staff@example.test")  # one person per email (uniq_person_email)
    revoked = User.objects.create_user(username="recon-picker-revoked")
    foreign = User.objects.create_user(username="recon-picker-foreign")
    make_membership(member, space)
    make_membership(revoked, space, status="revoked")
    make_membership(foreign, other)
    actor = User.objects.create_superuser(username="recon-picker-platform")
    client = APIClient()
    client.force_authenticate(actor)
    response = client.get(reverse("admin-machine-usage-candidates", kwargs={"pk": machine.pk}))
    assert response.status_code == 200
    assert response.data["count"] == 1
    assert [row["user_id"] for row in response.data["results"]] == [member.pk]


def _picked(user, machine):
    response = authenticated_client(user).get(reverse("admin-machine-usage-candidates", kwargs={"pk": machine.pk}))
    assert response.status_code == 200, response.data
    return {row["user_id"] for row in response.data["results"]}


@pytest.mark.django_db(transaction=True)
def test_usage_picker_keeps_unit_limited_staff_to_their_unit():
    lab = _lab("recon-unit")
    assert _picked(lab.lead, lab.machines[0]) == {lab.near.user.pk}
    assert _picked(lab.staff, lab.machines[0]) == {lab.near.user.pk, lab.far.user.pk}


@pytest.mark.django_db(transaction=True)
def test_usage_picker_for_an_ordinary_operator_lists_this_space_only():
    lab, away = _lab("recon-op"), _lab("recon-away")
    operator = community_member(lab.space, "recon-op-operator").user
    MachineOperator.objects.create(machine=lab.machines[0], user=operator, assigned_by=lab.staff,
                                   access_level="operate")
    assert _picked(operator, lab.machines[0]) == {lab.near.user.pk, lab.far.user.pk, operator.pk}
    foreign = authenticated_client(operator).get(
        reverse("admin-machine-usage-candidates", kwargs={"pk": away.machines[0].pk}))
    assert foreign.status_code == 404
    plain = authenticated_client(lab.near.user).get(
        reverse("admin-machine-usage-candidates", kwargs={"pk": lab.machines[0].pk}))
    assert plain.status_code in {403, 404}

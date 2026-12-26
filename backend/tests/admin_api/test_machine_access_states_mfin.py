"""MACH-FINISH: machine access grant and revoke against a retired machine and an already revoked grant (closed states)."""
import pytest
from django.urls import reverse

from apps.machines.models import Machine, MachineAccessGrant
from tests.flows.sweep_tenancy_world_gmach import worlds

pytestmark = pytest.mark.django_db


def _grant(client, tokens, **extra):
    body = {"machine_id": tokens["home:machine"], "member_ids": [tokens["home:operator_user"]], **extra}
    return client.post(reverse("admin-machine-access", args=[tokens["home_makerspace"]]), body, format="json")


def test_granting_on_a_retired_machine_is_refused_and_creates_no_grant():
    _home, _foreign, tokens, client = worlds()
    Machine.objects.filter(pk=tokens["home:machine"]).update(is_active=False, status="offline")
    response = _grant(client, tokens)
    assert (response.status_code, response.data.get("code")) == (409, "machine_retired"), (response.status_code, response.data)
    assert not MachineAccessGrant.objects.filter(machine_id=tokens["home:machine"]).exists()


def test_revoking_a_grant_twice_is_200_both_times_and_the_first_revocation_stands():
    _home, _foreign, tokens, client = worlds()
    made = _grant(client, tokens)
    assert made.status_code == 201 and made.data["granted"], made.data
    grant_id = made.data["granted"][0]["id"]
    url = reverse("admin-machine-access-revoke", args=[grant_id])
    first = client.post(url, {"reason": "Left the team"}, format="json")
    assert first.status_code == 200, first.data
    revoked_at = MachineAccessGrant.objects.get(pk=grant_id).revoked_at
    assert revoked_at is not None
    again = client.post(url, {"reason": "Left the team"}, format="json")
    assert (again.status_code, again.data.get("code")) == (200, None), (again.status_code, again.data)
    assert MachineAccessGrant.objects.get(pk=grant_id).revoked_at == revoked_at


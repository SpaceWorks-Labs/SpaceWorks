"""aud-security-3 LOP-F1: naming a person on an incident never tells whether an account id exists elsewhere."""
import pytest

from apps.accounts.rbac import Action
from apps.maintenance.incidents.models import Incident
from tests.maintenance.test_incident_assignees_0120 import _incident_space
from tests.machines.certification_helpers import _manager, _member
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("field", ["involved_user_id", "sponsor_user_id"])
def test_an_outsider_and_a_missing_account_get_the_same_refusal(field):
    space, elsewhere = _incident_space("person-here"), _incident_space("person-there")
    head, _ = _manager(space, "person-head", actions=(Action.MANAGE_MAKERSPACE,))
    insider, _ = _member(space, "person-in")
    outsider, _ = _member(elsewhere, "person-out")
    client = authenticated_client(head)
    url = f"/api/v1/admin/makerspaces/{space.pk}/incidents"

    def report(pk):
        return client.post(url, {"title": "Cut finger", field: pk}, format="json")

    refused, missing = report(outsider.pk), report(99999999)
    assert refused.status_code == missing.status_code == 400
    assert refused.content == missing.content
    assert list(refused.data) == [field.removesuffix("_id")]
    assert not Incident.objects.exists()
    assert report(insider.pk).status_code == 201
    assert getattr(Incident.objects.get(), field) == insider.pk

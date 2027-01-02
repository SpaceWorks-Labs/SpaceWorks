"""Global governance survives linked optional modules without creating staff identity."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership
from apps.organizations.models import Organization, OrganizationMakerspace, OrganizationMembership
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch
from tests.organizations.test_cross_audit_governance_cx9_wp4 import setup
from tests.stage4.helpers import bearer_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_organizations]


def snapshot():
    return (list(Organization.objects.order_by("pk").values()),
        list(OrganizationMembership.objects.order_by("pk").values()),
        list(OrganizationMakerspace.objects.order_by("pk").values()),
        list(MakerspaceMembership.all_tracks.order_by("pk").values()), AuditLog.objects.count())


@pytest.mark.parametrize("key", ["member_accounts", "membership", "mobile", "presence", "events",
                                  "bookings", "machines", "payments", "notifications", "reports"])
def test_linked_module_switches_preserve_global_governance_and_person_identity(key):
    org, actor, _ = setup()
    space = live_space("wp4-org-optional", MODULE_KEYS)
    OrganizationMakerspace.objects.create(organization=org, makerspace=space, relationship="owner")
    client = bearer_client(actor, recent=True)
    before = snapshot()
    detail = reverse("admin-organization-detail", args=[org.pk])
    roster = reverse("admin-organization-memberships", args=[org.pk])
    expected = []
    for index in range(3):
        if index == 1:
            original = switch(space, key)
        elif index == 2:
            switch(space, key, original=original)
        with no_domain_writes():
            response = client.get(detail)
            members = client.get(roster)
        assert (response.status_code, response.data.get("code")) == (200, None)
        assert (members.status_code, members.data["count"]) == (200, 1)
        assert [row["user_id"] for row in members.data["results"]] == [actor.pk]
        expected.append(response.data)
        assert snapshot() == before
    assert expected[0] == expected[1] == expected[2]
    assert MakerspaceMembership.all_tracks.filter(user=actor, makerspace=space).count() == 0


@pytest.mark.parametrize("field,value,maximum", [("name", "界", 200), ("slug", "a", 50)])
def test_organization_profile_maximum_and_next_character_keep_exact_field_error(field, value, maximum):
    org, actor, _ = setup()
    client = bearer_client(actor, recent=True)
    url = reverse("admin-organization-detail", args=[org.pk])
    response = client.patch(url, {field: value * maximum}, format="json")
    assert (response.status_code, response.data.get("code")) == (200, None)
    org.refresh_from_db()
    assert getattr(org, field) == value * maximum
    before = snapshot()
    with no_domain_writes():
        refused = client.patch(url, {field: value * (maximum + 1)}, format="json")
    assert refused.status_code == 400
    assert set(refused.data) == {field}
    assert [error.code for error in refused.data[field]] == ["max_length"]
    assert snapshot() == before
    assert AuditLog.objects.filter(action="organization.profile_updated", target_id=str(org.pk)).count() == 1

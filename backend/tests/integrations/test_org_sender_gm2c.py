"""GAP-MEMBER2C (decisions 1169, 1174): the co-host sender edit in each role, with a closed organisation.

* anonymous 401; an organisation member holding no profile authority 403; a person outside the organisation answers
  exactly like an unknown organisation (404, same body); nothing is stored and nothing is audited;
* an organisation that was switched off (`is_active = false`) no longer takes the edit from its own admin.
"""
import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.integrations.models_org_sender import OrganizationEmailSender
from apps.organizations.models import OrganizationMembership
from tests.organizations.test_org_authority import make_organization, make_user

pytestmark = pytest.mark.django_db
BODY = {"sender_name": "Robotics Club", "reply_to": "hello@club.example"}


def _client(user):
    api = APIClient()
    api.force_authenticate(user)
    return api


def _url(pk):
    return f"/api/v1/admin/organizations/{pk}/email-sender/"


def test_the_sender_edit_refuses_each_wrong_role_and_stores_nothing():
    org = make_organization("gm2c-sender")
    plain = make_user("gm2c-sender-plain")
    OrganizationMembership.objects.create(organization=org, user=plain, governance_actions=[])
    outsider = make_user("gm2c-sender-outsider")
    assert APIClient().put(_url(org.pk), BODY, format="json").status_code == 401
    assert _client(plain).put(_url(org.pk), BODY, format="json").status_code == 403
    foreign = _client(outsider).put(_url(org.pk), BODY, format="json")
    missing = _client(outsider).put(_url(987654), BODY, format="json")
    assert (foreign.status_code, foreign.json()) == (missing.status_code, missing.json()) == (404, missing.json())
    assert not OrganizationEmailSender.objects.exists()
    assert not AuditLog.objects.filter(action="organization.email_sender_updated").exists()


def test_a_switched_off_organisation_no_longer_takes_the_edit_from_its_own_admin():
    org = make_organization("gm2c-sender-off")
    admin = make_user("gm2c-sender-admin")
    OrganizationMembership.objects.create(organization=org, user=admin, governance_actions=["manage_organization_profile"])
    assert _client(admin).put(_url(org.pk), BODY, format="json").status_code == 200
    org.is_active = False
    org.save(update_fields=["is_active"])
    refused = _client(admin).put(_url(org.pk), {"sender_name": "Changed", "reply_to": ""}, format="json")
    assert refused.status_code == 404  # `visible_organizations` hides an inactive organisation from its members
    assert OrganizationEmailSender.objects.get(organization=org).sender_name == "Robotics Club"

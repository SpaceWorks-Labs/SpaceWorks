"""GAP-MEMBER3 (decisions 1150, 1169): edit-flow states, roles and foreign ids of the organization detail routes.

Live = an organization its governor edits; closed = deleted (every further edit is the exact 404). A plain member of the
organization (no governance action) is refused with the exact 403; a stranger and an unknown id answer identically.
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.organizations import governance
from apps.organizations.models import Organization, OrganizationMembership

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _recent_reauth(monkeypatch):
    monkeypatch.setattr("apps.accounts.reauthentication.require_recent_reauth", lambda request: None)
    monkeypatch.setattr("apps.organizations.views_governance.require_recent_reauth", lambda request: None)


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _world(slug):
    org = Organization.objects.create(name=slug.title(), slug=slug)
    governor = User.objects.create_user(username=f"{slug}-governor")
    OrganizationMembership.objects.create(organization=org, user=governor, governance_actions=sorted(governance.GOVERNANCE_ACTIONS))
    plain = User.objects.create_user(username=f"{slug}-plain")
    OrganizationMembership.objects.create(organization=org, user=plain)
    stranger = User.objects.create_user(username=f"{slug}-stranger")
    return org, governor, plain, stranger


def _detail(pk):
    return reverse("admin-organization-detail", kwargs={"pk": pk})


def test_the_governor_edits_a_live_organization_and_a_plain_member_is_refused_403_unchanged():
    org, governor, plain, _stranger = _world("gmem3-org-edit")
    assert _client(governor).patch(_detail(org.pk), {"name": "Renamed"}, format="json").status_code == 200
    refused = _client(plain).patch(_detail(org.pk), {"name": "Hijacked"}, format="json")
    assert (refused.status_code, refused.data["code"]) == (403, "permission_denied")
    assert Organization.objects.get(pk=org.pk).name == "Renamed"
    assert not AuditLog.objects.filter(actor=plain).exists()


def test_a_stranger_gets_exactly_what_an_unknown_organization_gets_on_edit_and_delete():
    org, _governor, _plain, stranger = _world("gmem3-org-foreign")
    for verb, body in (("patch", {"name": "Stolen"}), ("delete", None)):
        real = getattr(_client(stranger), verb)(_detail(org.pk), body, format="json")
        unknown = getattr(_client(stranger), verb)(_detail(999999), body, format="json")
        assert real.status_code == unknown.status_code == 404 and real.data == unknown.data, verb
    assert Organization.objects.get(pk=org.pk).name == "Gmem3-Org-Foreign"


def test_deleting_is_204_once_a_plain_member_is_refused_and_every_edit_after_it_is_the_exact_404():
    org, governor, plain, _stranger = _world("gmem3-org-delete")
    refused = _client(plain).delete(_detail(org.pk))
    assert (refused.status_code, refused.data["code"]) == (403, "permission_denied")
    assert Organization.objects.filter(pk=org.pk).exists()
    assert _client(governor).delete(_detail(org.pk)).status_code == 204
    for verb, body in (("patch", {"name": "Late"}), ("delete", None)):
        late = getattr(_client(governor), verb)(_detail(org.pk), body, format="json")
        assert (late.status_code, late.data["code"]) == (404, "not_found"), verb
    assert not Organization.objects.filter(pk=org.pk).exists()


def test_resubmit_and_review_answer_a_stranger_exactly_like_an_unknown_organization():
    org, _governor, _plain, stranger = _world("gmem3-org-review")
    for name, status in (("admin-organization-resubmit", 404), ("admin-organization-review", 403)):  # review is platform-only
        real = _client(stranger).post(reverse(name, kwargs={"pk": org.pk}), {}, format="json")
        unknown = _client(stranger).post(reverse(name, kwargs={"pk": 999999}), {}, format="json")
        assert real.status_code == unknown.status_code == status and real.data == unknown.data, name

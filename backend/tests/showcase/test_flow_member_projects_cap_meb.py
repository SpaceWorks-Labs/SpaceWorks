"""MONEY-EVT-B section C (decision 1227): the member project create is closed at the cap and scoped to its caller.

Closed = the caller already holds 50 projects (`MAX_PROJECTS`): the create is refused 400 on `projects`, nothing is stored
and nothing audited. Tenancy = a project is created into the caller's own profile only; another member's cap and list
are untouched, and a second member at the same moment still creates (the home control).
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.account_profile import account_profile_for
from apps.makerspaces.models import AccountProject
from apps.makerspaces.showcase_project_write import MAX_PROJECTS

from .conftest import client_for

pytestmark = pytest.mark.django_db


def _fill(user, count):
    profile = account_profile_for(user)
    AccountProject.objects.bulk_create(
        [AccountProject(profile=profile, position=i, title=f"p{i}") for i in range(count)])


def test_a_member_at_the_cap_is_refused_400_with_nothing_stored_and_one_below_the_cap_still_creates(ada):
    url = reverse("member-projects")
    _fill(ada, MAX_PROJECTS - 1)
    last = client_for(ada).post(url, {"title": "last one"}, format="json")  # control: one below the cap succeeds
    assert last.status_code == 201
    audited = AuditLog.objects.filter(actor=ada, action="member.project_created").count()
    refused = client_for(ada).post(url, {"title": "one too many"}, format="json")
    assert refused.status_code == 400 and "projects" in refused.data
    assert AccountProject.objects.filter(profile__user=ada).count() == MAX_PROJECTS
    assert not AccountProject.objects.filter(title="one too many").exists()
    assert AuditLog.objects.filter(actor=ada, action="member.project_created").count() == audited


def test_a_project_is_created_into_the_callers_own_profile_and_another_members_cap_does_not_apply(ada, grace):
    url = reverse("member-projects")
    _fill(ada, MAX_PROJECTS)
    assert client_for(ada).post(url, {"title": "refused"}, format="json").status_code == 400
    created = client_for(grace).post(url, {"title": "Grace's"}, format="json")  # home control: not refused
    assert created.status_code == 201
    row = AccountProject.objects.get(pk=created.data["id"])
    assert row.profile.user_id == grace.pk
    assert AccountProject.objects.filter(profile__user=ada).count() == MAX_PROJECTS
    ada_titles = [p["title"] for p in client_for(ada).get(url).data["results"]]
    assert "Grace's" not in ada_titles
    assert [p["title"] for p in client_for(grace).get(url).data["results"]] == ["Grace's"]

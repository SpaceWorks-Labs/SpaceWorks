"""MEMBER-FINISH-B (decisions 1220, 1221): the two page-builder follow-ups left by GAP-MEMBER3C, over real sessions.

(b) A person whose ONLY standing is an organization governance seat reaches the organization page builder: the surface
    gate admits `organization-public-page-*` on a governance seat alone (decision 1070) and the view's own per-organization
    governor gate then decides. A plain account, a governor of another organization and a members-only seat are refused.
(c) An archived space is absent for everyone, its own Space Manager included: the page builder answers the same 404
    `not_found` an unknown space id answers, exactly like `servable_queryset` does for the rest of the admin
    (`apps/makerspaces/servability.py`: "Archived spaces stay unservable for everyone"; decision 1081 (2): an archived
    space conceals with the answer a missing id gets, status, code and body).
"""
import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from apps.organizations.governance import MANAGE_ORGANIZATION_PROFILE
from apps.organizations.models import Organization, OrganizationMembership
from tests.return_helpers import authenticated_client
from tests.stage4.helpers import bearer_client

from .conftest import page_owner  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def _url(kind, name, owner_pk):
    return reverse(f"{kind}-public-page-{name}", kwargs={"pk": owner_pk})


def _call(client, method, url, body=None):
    send = getattr(client, method)
    return send(url) if body is None else send(url, body, format="json")


def _account(username, org=None, actions=()):
    user = User.objects.create_user(username=username, email=f"{username}@example.test",
                                    access_status=User.AccessStatus.ACTIVE)
    if org is not None:
        OrganizationMembership.objects.create(organization=org, user=user, governance_actions=list(actions))
    client = bearer_client(user, recent=True)
    client.defaults["HTTP_HOST"] = "localhost"
    return client


def test_a_pure_organization_governor_runs_the_page_builder_and_everyone_else_is_refused_exactly():
    org = Organization.objects.create(name="Finish B Pages", slug="finish-b-pages")
    other = Organization.objects.create(name="Finish B Other", slug="finish-b-other")
    governor = _account("fb-pure-governor", org, [MANAGE_ORGANIZATION_PROFILE])
    state = governor.get(_url("organization", "editor", org.pk))
    assert state.status_code == 200 and state.data["version"] == 0
    claimed = governor.put(_url("organization", "handle", org.pk), {"version": 0, "handle": "fb.pages"}, format="json")
    assert claimed.status_code == 200 and claimed.data["handle"] == "fb.pages" and claimed.data["version"] == 1
    assert governor.get(_url("organization", "editor", org.pk)).data["version"] == 1
    refused = {
        "plain account": _account("fb-plain"),
        "governor of another organization": _account("fb-other-governor", other, [MANAGE_ORGANIZATION_PROFILE]),
        "members-only seat": _account("fb-members-only", org, ["manage_organization_members"]),
    }
    for who, client in refused.items():
        for method, url, body in (("get", _url("organization", "editor", org.pk), None),
                                  ("put", _url("organization", "handle", org.pk), {"version": 1, "handle": "fb.stolen"})):
            got = _call(client, method, url, body)
            assert (got.status_code, got.data["code"]) == (403, "permission_denied"), (who, method, got.data)
    assert governor.get(_url("organization", "editor", org.pk)).data["handle"] == "fb.pages"
    ghost = governor.get(_url("organization", "editor", 10**9))
    assert (ghost.status_code, ghost.data["code"]) == (403, "permission_denied")  # an unknown id cannot be probed


def test_an_archived_space_answers_its_own_manager_exactly_what_an_unknown_space_answers_on_the_page_builder(page_owner):
    space, manager = page_owner
    client = authenticated_client(manager)
    unknown_pk = 10**9
    routes = (("get", "editor", None), ("put", "editor", {"version": 0, "document": {}}),
              ("put", "handle", {"version": 0, "handle": "fb.archived"}), ("post", "publish", {"version": 0}),
              ("post", "unpublish", {"version": 0}), ("post", "preview", {"version": 0, "document": {}}),
              ("get", "revisions", None), ("get", "handle-availability", None))

    def send(method, name, body, pk):
        return _call(client, method, _url("makerspace", name, pk), body)

    live = send("get", "editor", None, space.pk)
    assert live.status_code == 200 and live.data["version"] == 0  # home control: the same call is open while the space is live
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    before = AuditLog.objects.count()
    for method, name, body in routes:
        archived, unknown = send(method, name, body, space.pk), send(method, name, body, unknown_pk)
        assert (archived.status_code, archived.data) == (unknown.status_code, unknown.data), (name, archived.data)
        assert (archived.status_code, archived.data["code"]) == (404, "not_found"), (method, name)
    assert AuditLog.objects.count() == before
    Makerspace.objects.filter(pk=space.pk).update(archived_at=None)
    assert send("get", "editor", None, space.pk).status_code == 200

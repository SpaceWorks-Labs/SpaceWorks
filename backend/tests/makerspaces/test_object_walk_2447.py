"""Decision 2447 for addresses that take an object id and name no space: the object of a paused, archived or
moved-out space answers exactly like an id that does not exist, to whoever has nothing to do with that space.

The routes come from the URL configuration, the object behind each from the tenant registry.
"""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.urls import resolve
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.rbac_actions import ORGANIZATION_GRANTABLE_ACTIONS
from apps.apiclients.models_tokens import PersonalAccessToken
from apps.makerspaces.models import Makerspace
from apps.organizations.models import Organization, OrganizationMakerspace, OrganizationMembership
from apps.tenant_migration import hidden_space_answers, locked_request
from apps.tenant_migration.hidden_space_caller import OBJECT_RESOLVERS
from apps.tenant_migration.http_tenant_resolution import declaration_for
from apps.tenant_migration.hidden_space_caller import HOLDER_FIELDS, HOLDER_PARENTS
from tests.api_r2.test_person_credentials import _manager
from tests.makerspaces import object_walk_support as support
from tests.makerspaces.object_walk_reasons import DEVICE, GLOBAL, REASONS
from tests.makerspaces.test_membership_j1 import user
from tests.makerspaces.test_space_relation_routes_r2 import _space
from tests.return_helpers import authenticated_client, make_user
from tests.stage4.helpers import bearer_client

STATES = {
    "suspended": {"lifecycle_state": "suspended"},
    "archived": {"archived_at": timezone.now()},
    "movedout": {"lifecycle_state": "migrated_out"},
}
HEADERS = ("Content-Type", "WWW-Authenticate", "Cache-Control", "Retry-After", "Location", "Allow", "ETag",
           "Content-Disposition", "Last-Modified")


def _answer(client, method, url):
    cache.clear()  # throttles
    response = getattr(client, method)(url, None if method == "get" else {}, format="json")
    body = b"" if response.streaming else response.content
    return response.status_code, body, tuple(response.headers.get(name) for name in HEADERS)


def _callers(state):
    manager = _manager(_space("objects-elsewhere-" + state))
    home = Makerspace.objects.get(slug="objects-elsewhere-" + state)
    _token, raw = PersonalAccessToken.issue(user=manager, name="walk", scopes=["staff:read"], makerspace=home,
                                            days=30, mfa_claims={})
    bearer = APIClient()
    bearer.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
    callers = {"visitor": APIClient(), "stranger": authenticated_client(user("objects-stranger-" + state)),
               "other manager": authenticated_client(manager), "other manager's token": bearer}
    for client in callers.values():
        client.raise_request_exception = False
    return callers


def _walk(build):
    """(method, route, url of no object, url of the built object, whether it is the builder's owner's own)."""
    walk = []
    for route, name, _view, methods in support.object_routes():
        for method in methods:
            if _reason(route, name, method) is not None:
                continue
            found = support.selector(route, name, method)
            if not isinstance(found, str):
                key, label, field = found
                row = build.get(label)
                value = getattr(row, field)
                walk.append((method, route, support.address(route, key, support.missing_value(value)),
                             support.address(route, key, value), _is_owners(row, build)))
    return walk


def _is_owners(row, build):
    owner = build.made[get_user_model()]
    rows = [row, *(getattr(row, name, None) for name in HOLDER_PARENTS)]
    return any(field.name in HOLDER_FIELDS and getattr(item, field.attname) == owner.pk
               for item in rows if hasattr(item, "_meta") for field in item._meta.concrete_fields)


def _entitled(space, state, owner):
    """Own manager, organization manager, platform superadmin and the object's owner."""
    organization = Organization.objects.create(name="Walk " + state, slug="walk-org-" + state)
    OrganizationMakerspace.objects.create(organization=organization, makerspace=space, relationship="owner")
    through_org = user("objects-org-" + state)
    OrganizationMembership.objects.create(organization=organization, user=through_org,
                                          granted_actions=sorted(ORGANIZATION_GRANTABLE_ACTIONS))
    operator = make_user("objects-operator-" + state, role="superadmin", access_status="active",
                         is_superuser=True, is_staff=True)
    callers = {"own manager": _manager(space), "organization manager": through_org, "superadmin": operator,
               "owner": owner}
    clients = {who: bearer_client(person) for who, person in callers.items()}
    for client in clients.values():
        client.raise_request_exception = False
    return clients


@pytest.mark.parametrize("state", STATES)
@pytest.mark.django_db
def test_the_spaces_own_people_are_never_answered_as_strangers(state, monkeypatch):
    space = _space("insiders-" + state)
    build = support.Builder(space, user("objects-holder-" + state))
    # Addresses that read no sign-in (public pages, station cookies, device enrolment) answer a manager as anybody.
    walk = [row for row in _walk(build) if resolve(row[3]).func.cls.authentication_classes
            and not any(part in row[1] for part in ("stations/", "device/enrollments"))]
    clients = _entitled(space, state, build.made[get_user_model()])
    reads = [(who, real) for who, client in clients.items() for method, _route, _missing, real, own in walk
             if method == "get" and (who != "owner" or own)
             and _answer(client, method, real)[0] < 300]
    Makerspace.objects.filter(pk=space.pk).update(**STATES[state])
    replaced = []
    original = hidden_space_answers._missing_objects_answer
    monkeypatch.setattr(hidden_space_answers, "_missing_objects_answer",
                        lambda request, match, parsed: replaced.append((who, request.method, request.path))
                        or original(request, match, parsed))
    for who, client in clients.items():
        for method, _route, _missing, real, own in walk:
            if who != "owner" or own:
                _answer(client, method, real)
    assert not replaced, f"{len(replaced)} answered as to a stranger\n" + "\n".join(map(str, replaced[:60]))
    gated, refuse = [], locked_request._locked_api_response
    monkeypatch.setattr(locked_request, "_locked_api_response",
                        lambda *args: gated.append(True) or refuse(*args))
    lost = []
    for who, url in reads:
        gated.clear()
        # A page the gate never refused answers by its own view's scope, as it did before the gate was asked.
        # A paused space tells a holder who is not staff only on the addresses that select one object; their
        # reimbursement and tracking-token pages stay "not found", as every such read did before.
        if who == "owner" and state == "suspended" and declaration_for(resolve(url.split("?")[0]), "GET").resolver \
                not in OBJECT_RESOLVERS:
            continue
        if _answer(clients[who], "get", url)[0] == 404 and gated:
            lost.append(f"{who} | {url}")
    assert not lost, f"{len(lost)} became not found\n" + "\n".join(lost[:60])


def _reason(route, name, method):
    if name in REASONS:
        return REASONS[name]
    found = support.selector(route, name, method)
    if found == "resolver global":
        return GLOBAL
    if found == "resolver device_header":
        return DEVICE
    return None


def test_every_address_with_an_id_is_walked_or_named():
    uncovered = sorted({
        f"{name} ({route}): {found}"
        for route, name, _view, methods in support.object_routes() for method in methods
        if _reason(route, name, method) is None
        and isinstance(found := support.selector(route, name, method), str)
    })
    assert not uncovered, "\n".join(uncovered)


@pytest.mark.parametrize("state", STATES)
@pytest.mark.django_db
def test_an_object_of_the_space_looks_like_no_object(state):
    space = _space("objects-" + state)
    walk = _walk(support.Builder(space, user("objects-owner-" + state)))
    Makerspace.objects.filter(pk=space.pk).update(**STATES[state])
    differ = []
    for who, client in _callers(state).items():
        for method, route, missing_url, real_url, _own in walk:
            missing, real = _answer(client, method, missing_url), _answer(client, method, real_url)
            if real != missing:
                differ.append(f"{who} | {method.upper()} {route[7:]} | missing {missing[0]} {missing[1][:80]!r} | "
                              f"{state} {real[0]} {real[1][:80]!r} | {missing[2] if missing[2] != real[2] else ''}")
    assert len(walk) > 400, len(walk)
    assert not differ, f"{len(differ)} differ\n" + "\n".join(differ)

"""GAP-MEMBER2 role-family and tenancy sweep for the write routes of accounts, makerspaces, integrations,
notifications, analytics, apiclients, organizations and the membership slice of admin_api (decisions 1150, 1168).

Three invariants, asserted per route with exact statuses (no set membership):

* ANONYMOUS -- a route whose view demands authentication answers an anonymous caller with exactly the challenge DRF
  gives it (401 when its first authenticator can challenge, else 403), and nothing is audited.
* PLAIN MEMBER -- on a staff route (``admin/...``), a signed-in member of the space who holds no staff action is refused
  BEFORE the body is read: exactly the pinned status, which is always a refusal (403, or the concealing 404), never a 400
  validation answer and never a success.  A route that validates first is a defect and sits in ``VALIDATES_FIRST``.
* FOREIGN SPACE == UNKNOWN SPACE -- on a staff route carrying ``<makerspace_id>``, a Space Manager of space A addressing
  space B receives exactly what an unknown space id receives (status AND body), so existence never leaks.

The route keys live in ``gmem_keys.json``; the exact member statuses live in ``gmem_role_pins.json``.
"""
import json
import re
import uuid
from pathlib import Path

import pytest
from django.urls import Resolver404, resolve
from rest_framework.test import APIClient, APIRequestFactory

from apps.audit.models import AuditLog
from tests.flows import route_enum
from tests.r2_superadmin_local.helpers import api, manager, member, space

pytestmark = pytest.mark.django_db
HERE = Path(__file__).parent
KEYS = [tuple(k) for k in json.loads((HERE / "gmem_keys.json").read_text(encoding="utf-8"))]
_PINS_FILE = HERE / "gmem_role_pins.json"
PINS = json.loads(_PINS_FILE.read_text(encoding="utf-8")) if _PINS_FILE.is_file() else None
ZERO_UUID = "00000000-0000-0000-0000-000000000001"


def _routes():
    info = route_enum.http_routes()
    return {k: info[k]["route"] for k in KEYS if k in info}


def _path_for(route, space_pk):
    base = route_enum.normalise(route)
    for fill in ("1", ZERO_UUID, "x", "a" * 32, "a" * 43):
        path = re.sub(r"<makerspace_id>", str(space_pk), base)
        path = re.sub(r"/makerspaces/<pk>/", f"/makerspaces/{space_pk}/", path)  # page-editor routes: pk is the space
        path = re.sub(r"<\w+>", fill, path).split("?")[0]
        try:
            resolve(path)
            return path
        except Resolver404:
            continue
    return None


def _view_class(path):
    cb = resolve(path).func
    return getattr(cb, "cls", None) or getattr(cb, "view_class", None)


def _is_public(cls):
    from rest_framework.permissions import AllowAny

    perms = list(getattr(cls, "permission_classes", None) or [])
    return not perms or any(p is AllowAny for p in perms)


def _anonymous_status(path):
    cls = _view_class(path)
    view = cls()
    request = view.initialize_request(APIRequestFactory().get("/"))
    return 401 if view.get_authenticate_header(request) else 403


ROUTES = _routes()


def _perm_names(key):
    path = _path_for(ROUTES[key], 1)
    if not path:
        return ()
    cls = _view_class(path)
    return tuple(p.__name__ for p in (getattr(cls, "permission_classes", None) or []))


def _staff(key):
    return bool({"IsActiveStaff", "IsActiveSuperAdmin"} & set(_perm_names(key)))


# Any signed-in account may create an organization (policy-gated), so the member probe is not a refusal there.
SELF_SERVICE = {("auth-organizations-self-service", "POST")}
STAFF = sorted(k for k in ROUTES if _staff(k) and k not in SELF_SERVICE)
with_space = sorted(k for k in STAFF if "<makerspace_id>" in route_enum.normalise(ROUTES[k]))


def _verb(key):
    return key[1] if key[1] != "*" else "POST"


def _call(client, key, space_pk):
    path = _path_for(ROUTES[key], space_pk)
    assert path, f"cannot build a URL for {key}"
    return path, client.generic(_verb(key), path, "{}", content_type="application/json")


def _observe(response):
    data = getattr(response, "data", None)
    code = data.get("code") if isinstance(data, dict) and response.status_code >= 400 else None
    return [response.status_code, code]


def _audited():
    return AuditLog.objects.exclude(action="rls.capability_used").count()


@pytest.mark.parametrize("key", sorted(ROUTES), ids=lambda k: f"{k[0]}-{k[1]}")
def test_anonymous_gets_the_exact_challenge_on_every_authenticated_route(key):
    lab = space("gmem-anon")
    path = _path_for(ROUTES[key], lab.pk)
    assert path, f"cannot build a URL for {key}"
    cls = _view_class(path)
    if _is_public(cls):
        pytest.skip("public by design: the roles cell is N/A for this route")
    before = _audited()
    response = api().generic(_verb(key), path, "{}", content_type="application/json")
    assert response.status_code == _anonymous_status(path), (key, response.status_code)
    assert _audited() == before


@pytest.mark.parametrize("key", STAFF, ids=lambda k: f"{k[0]}-{k[1]}")
def test_a_plain_member_is_refused_before_the_body_is_read_on_every_staff_route(key):
    lab = space("gmem-member")
    plain = api(member(lab, "gmem-plain"))
    before = _audited()
    _path, response = _call(plain, key, lab.pk)
    observed = _observe(response)
    if PINS is None:
        print("GMEMOBS:" + json.dumps([f"{key[0]}|{key[1]}", observed]))
        return
    assert observed == PINS[f"{key[0]}|{key[1]}"], (key, observed)
    assert response.status_code in (403, 404), (key, observed, "a member must be refused, not validated or served")
    assert _audited() == before


def _unknown_pk(lab):
    return uuid.uuid4() if isinstance(lab.pk, uuid.UUID) else 10**9


@pytest.mark.parametrize("key", with_space, ids=lambda k: f"{k[0]}-{k[1]}")
def test_a_foreign_space_id_answers_exactly_like_an_unknown_one(key):
    mine, theirs = space("gmem-ten-a"), space("gmem-ten-b")
    boss = api(manager(mine, "gmem-ten-boss"))
    _p, foreign = _call(boss, key, theirs.pk)
    _p, unknown = _call(boss, key, _unknown_pk(theirs))
    assert foreign.status_code == unknown.status_code, (key, foreign.status_code, unknown.status_code)
    assert getattr(foreign, "data", None) == getattr(unknown, "data", None), key
    assert foreign.status_code in (403, 404), (key, foreign.status_code)


ORG_PAGE = sorted(k for k in STAFF if k[0].startswith("organization-public-page") and "<pk>" in ROUTES[k])


@pytest.mark.parametrize("key", ORG_PAGE, ids=lambda k: f"{k[0]}-{k[1]}")
def test_a_member_gets_the_same_page_builder_refusal_for_a_real_and_an_unknown_organization(key):
    """Decision 2444: 403 for both, same body, so an organization id cannot be probed."""
    from apps.organizations.models import Organization

    plain = api(member(space("gmem-org-page"), "gmem-org-plain"))
    org = Organization.objects.create(name="Gmem Org", slug="gmem-org")
    answers = []
    for pk in (org.pk, 10**9):
        path = re.sub(r"<pk>", str(pk), route_enum.normalise(ROUTES[key]), count=1)
        path = re.sub(r"<\w+>", "1", path).split("?")[0]
        response = plain.generic(_verb(key), path, "{}", content_type="application/json")
        answers.append((response.status_code, getattr(response, "data", None)))
    assert answers[0] == answers[1], (key, answers)
    assert answers[0][0] == 403, (key, answers)

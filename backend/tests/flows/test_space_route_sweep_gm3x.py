"""GAP-MEMBER3B sweep over every open staff route that carries ``<makerspace_id>`` (decisions 1150, 1168, 1169, 1174).

One real space per route, five exact probes with body ``{}`` so the status shows whether the route authorizes BEFORE it
validates (a 400 for a stranger is a validate-before-authorize defect, 1169):

* anonymous                                     -> 401
* a plain member of the space                   -> pinned refusal
* a manager of ANOTHER space, real vs unknown   -> exactly equal (status and code)
* the space's own manager once it is ARCHIVED   -> pinned refusal, and nothing is written

Observations are pinned in ``gm3x_space_pins.json``; with no pins file the test prints ``GM3XSPACE:`` lines instead.
"""
import json
import re
from pathlib import Path

import pytest
from django.urls import Resolver404, resolve
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from tests.flows import route_enum
from tests.r2_superadmin_local.helpers import api, member
from tests.return_helpers import authenticated_client, make_member, make_space

pytestmark = pytest.mark.django_db
HERE = Path(__file__).parent
KEYS = [tuple(k) for k in json.loads((HERE / "gm3x_space_keys.json").read_text(encoding="utf-8"))]
_PINS = HERE / "gm3x_space_pins.json"
PINS = json.loads(_PINS.read_text(encoding="utf-8")) if _PINS.is_file() else None
ZERO_UUID = "00000000-0000-0000-0000-000000000001"
#: Routes whose foreign-vs-unknown answers differ; each is a reported defect, strict-xfailed by the test below.
KNOWN_DEFECTS: dict = {}


def _path_for(route, space_pk):
    base = route_enum.normalise(route)
    base = re.sub(r"(makerspaces/)<pk>", r"\g<1><makerspace_id>", base)  # the page builder addresses the space as <pk>
    for fill in ("1", ZERO_UUID, "x", "a" * 32):
        path = re.sub(r"<makerspace_id>", str(space_pk), base)
        path = re.sub(r"<\w+>", fill, path).split("?")[0]
        try:
            resolve(path)
            return path
        except Resolver404:
            continue
    return None


def _observe(response):
    data = getattr(response, "data", None)
    code = data.get("code") if isinstance(data, dict) and response.status_code >= 400 else None
    return [response.status_code, code]


def _send(client, key, path):
    verb = key[1] if key[1] != "*" else "POST"
    return client.generic(verb, path, "{}", content_type="application/json")


def test_every_open_space_route_authorizes_before_it_validates_and_hides_a_closed_space():
    routes = route_enum.http_routes()
    mine, theirs = make_space("gm3x-sweep-a"), make_space("gm3x-sweep-b")
    plain = member(mine, "gm3x-sweep-member")
    manager = make_member("gm3x-sweep-manager-a", mine)
    foreign = make_member("gm3x-sweep-manager-b", theirs)
    ghost_pk = 10**9
    observed, skipped, failures = {}, [], []
    for key in KEYS:
        info = routes.get(key)
        route = (info or {}).get("route") or ""
        if "<makerspace_id>" not in route and "makerspaces/<pk>" not in route:
            skipped.append(f"{key[0]}|{key[1]}")
            continue
        real_path, ghost_path = _path_for(route, mine.pk), _path_for(route, ghost_pk)
        if not (real_path and ghost_path):
            skipped.append(f"{key[0]}|{key[1]}")
            continue
        audits = AuditLog.objects.count()
        row = {"anon": _observe(_send(api(), key, real_path)),
               "member": _observe(_send(authenticated_client(plain), key, real_path)),
               "foreign": _observe(_send(authenticated_client(foreign), key, real_path)),
               "unknown": _observe(_send(authenticated_client(foreign), key, ghost_path))}
        Makerspace.objects.filter(pk=mine.pk).update(archived_at=timezone.now())
        row["archived"] = _observe(_send(authenticated_client(manager), key, real_path))
        Makerspace.objects.filter(pk=mine.pk).update(archived_at=None)
        observed[f"{key[0]}|{key[1]}"] = row
        if AuditLog.objects.count() != audits:
            failures.append((key, "wrote an audit row while refusing"))
        if row["foreign"] != row["unknown"] and f"{key[0]}|{key[1]}" not in KNOWN_DEFECTS:
            failures.append((key, "foreign != unknown", row["foreign"], row["unknown"]))
    if PINS is None:
        print("GM3XSPACE:" + json.dumps({"observed": observed, "skipped": skipped}))
        print("GM3XFAIL:" + json.dumps([[list(f[0]), *f[1:]] for f in failures]))
        return
    assert observed == PINS["observed"]
    assert skipped == PINS["skipped"]
    for row in observed.values():
        assert row["anon"][0] == 401
    assert not failures, failures


MEMBER_KEYS = [tuple(k) for k in json.loads((HERE / "gm3x_member_keys.json").read_text(encoding="utf-8"))]
_MPINS = HERE / "gm3x_member_pins.json"
MEMBER_PINS = json.loads(_MPINS.read_text(encoding="utf-8")) if _MPINS.is_file() else None


def test_a_member_of_an_archived_space_gets_exactly_what_an_unknown_space_gets_on_every_open_member_route():
    """Closed state of the member self-service routes: archiving the space conceals it from its own members."""
    routes = route_enum.http_routes()
    mine = make_space("gm3x-msweep-a")
    person = member(mine, "gm3x-msweep-member")
    client = authenticated_client(person)
    observed, skipped, failures = {}, [], []
    for key in MEMBER_KEYS:
        route = (routes.get(key) or {}).get("route") or ""
        if "<makerspace_id>" not in route and "makerspaces/<pk>" not in route:
            skipped.append(f"{key[0]}|{key[1]}")
            continue
        real_path, ghost_path = _path_for(route, mine.pk), _path_for(route, 10**9)
        audits = AuditLog.objects.count()
        live = _observe(_send(client, key, real_path))
        Makerspace.objects.filter(pk=mine.pk).update(archived_at=timezone.now())
        archived = _observe(_send(client, key, real_path))
        Makerspace.objects.filter(pk=mine.pk).update(archived_at=None)
        unknown = _observe(_send(client, key, ghost_path))
        observed[f"{key[0]}|{key[1]}"] = {"live": live, "archived": archived, "unknown": unknown}
        if archived != unknown:
            failures.append([key[0], key[1], archived, unknown])
        if AuditLog.objects.count() != audits and live[0] >= 400:
            failures.append([key[0], key[1], "audit row written by a refusal"])
    if MEMBER_PINS is None:
        print("GM3XMEMBER:" + json.dumps({"observed": observed, "skipped": skipped}))
        print("GM3XMFAIL:" + json.dumps(failures))
        return
    assert observed == MEMBER_PINS["observed"] and skipped == MEMBER_PINS["skipped"]
    assert not failures, failures


#: Organization page-builder routes answer a stranger 403 for a real organization and 404 for an unknown one. This is the
#: decided contract (1066 pins the 403; 1205: an organization's existence is public, so no leak); pinned by the last test.
KNOWN_ORG_DEFECTS = {(f"organization-public-page-{n}", v) for n, v in (
    ("assets", "POST"), ("asset", "DELETE"), ("editor", "PUT"), ("handle", "DELETE"), ("handle", "PUT"),
    ("preview", "POST"), ("publish", "POST"), ("unpublish", "POST"))}
ORG_KEYS = [tuple(k) for k in json.loads((HERE / "gm3x_org_keys.json").read_text(encoding="utf-8"))]
_OPINS = HERE / "gm3x_org_pins.json"
ORG_PINS = json.loads(_OPINS.read_text(encoding="utf-8")) if _OPINS.is_file() else None


def test_every_open_organization_page_route_authorizes_before_it_validates_and_hides_a_closed_organization():
    """Organization page builder: anonymous 401, a plain member refused, a stranger == unknown, an inactive org refused."""
    from rest_framework.test import APIClient

    from apps.accounts.models import User
    from apps.organizations import governance
    from apps.organizations.models import Organization, OrganizationMembership

    org = Organization.objects.create(name="Gm3x Org", slug="gm3x-org-sweep")
    governor = User.objects.create_user(username="gm3x-org-governor")
    OrganizationMembership.objects.create(organization=org, user=governor, governance_actions=sorted(governance.GOVERNANCE_ACTIONS))
    plain = User.objects.create_user(username="gm3x-org-plain")
    OrganizationMembership.objects.create(organization=org, user=plain)
    stranger = User.objects.create_user(username="gm3x-org-stranger")

    def client(user):
        c = APIClient(HTTP_HOST="localhost")
        c.force_authenticate(user)
        return c

    routes = route_enum.http_routes()
    observed, skipped, failures = {}, [], []
    for key in ORG_KEYS:
        route = (routes.get(key) or {}).get("route") or ""
        if "organizations/<pk>" not in route:
            skipped.append(f"{key[0]}|{key[1]}")
            continue
        real_path, ghost_path = (re.sub(r"<pk>", str(pk), route_enum.normalise(route), count=1) for pk in (org.pk, 10**9))
        real_path, ghost_path = (re.sub(r"<\w+>", "1", p).split("?")[0] for p in (real_path, ghost_path))
        audits = AuditLog.objects.count()
        row = {"anon": _observe(_send(APIClient(HTTP_HOST="localhost"), key, real_path)),
               "member": _observe(_send(client(plain), key, real_path)),
               "foreign": _observe(_send(client(stranger), key, real_path)),
               "unknown": _observe(_send(client(stranger), key, ghost_path))}
        Organization.objects.filter(pk=org.pk).update(is_active=False)
        row["inactive"] = _observe(_send(client(governor), key, real_path))
        Organization.objects.filter(pk=org.pk).update(is_active=True)
        observed[f"{key[0]}|{key[1]}"] = row
        if AuditLog.objects.count() != audits:
            failures.append([key[0], key[1], "audit row written by a refusal"])
        if row["foreign"] != row["unknown"] and key not in KNOWN_ORG_DEFECTS:
            failures.append([key[0], key[1], "foreign != unknown", row["foreign"], row["unknown"]])
    if ORG_PINS is None:
        print("GM3XORG:" + json.dumps({"observed": observed, "skipped": skipped}))
        print("GM3XOFAIL:" + json.dumps(failures))
        return
    assert observed == ORG_PINS["observed"] and skipped == ORG_PINS["skipped"]
    assert not failures, failures


def test_a_stranger_gets_403_on_a_real_organization_and_404_on_an_unknown_one_on_the_page_builder():
    """Reviewed contract (decisions 1066, 1205): organizations have public pages, so revealing that one exists is not a leak.

    A stranger is refused 403 `permission_denied` on a REAL organization (1066's D07 census pins "403 otherwise, also for a
    governor of another organization"), an unknown organization is 404 `not_found`, and a plain member is refused the same
    403. Pinned exactly for all eight routes so a change of this contract is a reviewed decision, not drift.
    """
    pins = ORG_PINS["observed"] if ORG_PINS else {}
    assert len(pins) == 8, "pins are recorded first"
    for name, row in pins.items():
        assert row["foreign"] == [403, "permission_denied"], name
        assert row["member"] == [403, "permission_denied"], name
        assert row["unknown"] == [404, "not_found"], name

"""D07 organization public-page editor matrix (round 14 lane E): the twelve `organization-public-page-*` mounts over HTTP.

`adapters/d07_org_page_kind` states the gate (organization governance, the platform superadmin refused, a native session refused);
this module runs every mount for the seven organization actors of `test_org_matrix_census_D07.org_world` on the browser and on a
native device session. The subject is built by the real writers (`public_page_services.save` / `change_handle`,
`public_page_assets.upload`): a draft with a claimed handle and one uploaded image on the main organization, and an organization
with no page and no handle (the first handle claim, which has no 30-day cooldown) for `PUT handle`.
Admitted -> the declared success status; refused -> exactly (403, permission_denied) with no domain write and no audit row.
Three extra actors hold a STAFF role in the home space (an account whose only standing is a governance seat is refused by the
surface gate, `d07_org_page_kind`): one with the profile seat (admitted), one with the members-only seat and one with no seat.
"""
from types import SimpleNamespace

import pytest
from django.db import transaction

from tests.census.adapters import d07_org_kind as kind
from tests.census.adapters import d07_org_page_kind as page_kind
from tests.census.inventory_census_D07 import answer, clients_for, operations, send, staff
from tests.census.test_org_matrix_census_D07 import org_world  # noqa: F401  (the organization actors/organizations world)

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.area_tenancy]
ORG_PAGE_OPS = [op for op in operations() if staff(op) and page_kind.is_org_page(op)]
PREFIX = "organization-public-page-"
# (url suffix, verb) -> (organization, success status, body factory(page) -> dict | None, extra path bindings factory(page))
ROUTES = {
    ("editor", "GET"): ("main", 200, None, None),
    ("editor", "PUT"): ("main", 200, lambda p: {"version": p.version, "document": p.document}, None),
    ("publish", "POST"): ("main", 200, lambda p: {"version": p.version, "draft_revision_id": p.draft_revision_id}, None),
    ("unpublish", "POST"): ("main", 200, lambda p: {"version": p.version}, None),
    ("handle", "PUT"): ("clean", 200, lambda p: {"version": 0, "handle": "d07-page-clean"}, None),
    ("handle", "DELETE"): ("main", 200, lambda p: {"version": p.version}, None),
    ("handle-availability", "GET"): ("main", 200, None, None),
    ("preview", "POST"): ("main", 200, lambda p: {"version": p.version, "document": p.document}, None),
    ("revisions", "GET"): ("main", 200, None, None),
    ("assets", "POST"): ("main", 201, lambda p: {"version": p.version, "file": p.upload(), "alt_text": "D07 image"}, None),
    ("asset", "GET"): ("main", 200, None, lambda p: {"asset_id": p.asset_id}),
    ("asset", "DELETE"): ("main", 200, lambda p: {"version": p.version}, lambda p: {"asset_id": p.asset_id}),
}


QUERIES = {("handle-availability", "GET"): {"handle": "d07-page-free"}}  # the availability probe reads `?handle=`; none is a 400 for the admitted actor


def _png():
    from io import BytesIO
    from PIL import Image
    buffer = BytesIO()
    Image.new("RGB", (32, 32), (10, 100, 200)).save(buffer, "PNG")
    return buffer.getvalue()


@pytest.fixture(scope="module", autouse=True)
def page_storage_double():
    """Explicit doubles for the object-storage calls of the page assets (DNS is blocked): writes are kept in memory and
    a read answers the stored private WebP, exactly the view's own response shape."""
    from unittest.mock import patch
    from django.http import HttpResponse
    objects = {}

    def read(key):
        response = HttpResponse(objects.get(key, b"webp"), content_type="image/webp")
        response["Cache-Control"] = "private, no-store"
        return response

    def drop(key):
        objects.pop(key, None)
        return True

    with patch("apps.makerspaces.website_assets._put", side_effect=lambda key, data, _type: objects.__setitem__(key, data)), \
            patch("apps.makerspaces.website_assets.delete_object", side_effect=drop), \
            patch("apps.makerspaces.public_page_asset_views.private_image_response", side_effect=read):
        yield


@pytest.fixture(scope="module")
def page_world(org_world, page_storage_double, django_db_blocker):  # noqa: F811
    from django.core.files.uploadedfile import SimpleUploadedFile
    from apps.makerspaces import public_page_assets as assets, public_page_services as services
    from apps.makerspaces.public_page_contract import empty_document
    from tests.census.assertions_census_D07 import rollback_block

    with django_db_blocker.unblock():
        governor = org_world.actors[kind.GOV_ALL]
        main = org_world.orgs["main"]
        services.save("organization", main.pk, actor=governor, version=0, document=empty_document("organization"))
        services.change_handle("organization", main.pk, actor=governor, version=1, handle="d07-page-main")
        with rollback_block():  # `assets.upload` opens durable transactions; the harness block is marked like a TestCase's
            uploaded = assets.upload("organization", main.pk, actor=governor, version=2,
                                     file=SimpleUploadedFile("d07.png", _png(), "image/png"), alt_text="D07 image")
        from apps.organizations.models import OrganizationMembership
        from tests.fixed_roles.helpers import staff_account
        from tests.stage4.helpers import bearer_client
        browser, native = dict(org_world.browser), dict(org_world.native)
        for name, seat in page_kind.SEATS.items():  # staff accounts that also hold (or lack) a governance seat
            actor = staff_account(org_world.home, "d07-page-" + name.replace("_", "-"), "inventory_manager")
            for org in (main, org_world.orgs["changes"]):
                if seat:
                    OrganizationMembership.objects.create(organization=org, user=actor, governance_actions=seat)
            browser[name], native[name] = bearer_client(actor, recent=True), clients_for(actor, org_world.home)["native"]  # staff: MFA stamped
        actor = staff_account(org_world.home, "d07-page-staff-without-seat", "inventory_manager")
        browser[page_kind.STAFF_ONLY], native[page_kind.STAFF_ONLY] = (
            bearer_client(actor, recent=True), clients_for(actor, org_world.home)["native"])
        # The organization editor is a platform-host surface (`organization_editor_origin_allowed`): the harness host
        # `testserver` is neither an infra nor a platform host there, so the origin gate raised NotFound and refused every actor.
        for client in browser.values():
            client.defaults["HTTP_HOST"] = "localhost"
        state = services.read_editor("organization", main.pk, actor=governor)
        assert state["handle"] == "d07-page-main" and state["assets"], state
        yield SimpleNamespace(
            org=org_world, browser=browser, native=native, orgs={"main": main, "clean": org_world.orgs["changes"]}, version=state["version"],
            document=state["document"], draft_revision_id=str(state["draft_revision_id"]), asset_id=uploaded["asset"]["id"],
            upload=lambda: SimpleUploadedFile("d07.png", _png(), "image/png"))


def route_key(op):
    return op.bare_name.removeprefix(PREFIX), op.method


@pytest.mark.parametrize("op", [pytest.param(op, id=op.method + ":" + op.path) for op in ORG_PAGE_OPS])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_every_organization_actor_gets_the_page_editor_outcome_membership_authority_decides(op, transport, page_world):
    from tests.census.assertions_census_D07 import rollback_block
    from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes

    world = page_world.org
    state, success, body, extra = ROUTES[route_key(op)]
    path = {"pk": page_world.orgs[state].pk, **(extra(page_world) if extra else {})}
    mismatches = {}
    for actor in page_kind.ACTORS:
        expected = page_kind.verdict(actor, transport)
        if expected is None:
            continue
        client = (page_world.browser if transport == "browser" else page_world.native)[actor]
        payload = body(page_world) if body else None
        if expected == "admitted":
            with rollback_block():
                response = send(client, op, body=payload, bindings=path, tenant=world.home.pk, query=QUERIES.get(route_key(op)))
                transaction.set_rollback(True)
            got = (response.status_code, None) if response.status_code == success else answer(response)
            want = (success, None)
        else:
            before = domain_audit_count()
            with no_domain_writes(route_name=op.bare_name):
                response = send(client, op, body=payload, bindings=path, tenant=world.home.pk, query=QUERIES.get(route_key(op)))
            assert domain_audit_count() == before, "a refused organization actor wrote an audit row"
            got, want = answer(response), expected
        if got != want:
            mismatches[actor] = (want, got, getattr(response, "data", None))
    assert mismatches == {}, (op.key, transport, mismatches)


def test_every_organization_page_mount_has_a_request_builder_and_none_is_a_role_row():
    from tests.census.inventory_census_D07 import role_subject
    assert {route_key(op) for op in ORG_PAGE_OPS} == set(ROUTES), "Every organization page mount needs exactly one builder"
    assert len(ORG_PAGE_OPS) == 12
    assert not any(role_subject(op) for op in ORG_PAGE_OPS), "an organization mount must not also be a role-matrix operation"


def test_a_pure_organization_governor_reaches_the_page_editor(page_world):
    """FIXED (FIX-EVENTS-3, green in fev3-14): an account whose only standing is a `manage_organization_profile` seat is refused
    by the surface gate with 403 "A staff role in this makerspace is required." before `read_organization_governor` can admit
    it. `surface_policy._delegated` admits a governance seat on its own only for `admin-organization*` url names, and the page
    editor is `organization-public-page-*`. The view's own gate and its owner-only docstring intend governors to edit the page."""
    op = next(op for op in ORG_PAGE_OPS if route_key(op) == ("editor", "GET"))
    world, state = page_world, page_world.orgs["main"]
    got = {actor: send(world.browser[actor], op, bindings={"pk": state.pk}, tenant=world.org.home.pk).status_code
           for actor in sorted(page_kind.PURE_GOVERNORS)}
    assert got == {actor: 200 for actor in page_kind.PURE_GOVERNORS}, got

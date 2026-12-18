"""GAP-LEND2 (decisions 1150/1169): the four equipment-kit write routes x every role x the archived state.

Roles come from ``ROLE_CATALOG`` (a new family joins on its own). Authority is exactly ``EDIT_INVENTORY``: a holder
acts, a staff role without it is a plain 403, a member of the space is a 404 (the scope answers first). Every refused
role posts an INVALID body, so a 400 would prove the route validated before it authorized (the rule is: authorize first).
"""
import pytest
from django.urls import reverse

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.inventory.equipment_kit_services import create_template
from apps.inventory.models_equipment_proposals import EquipmentKitTemplate, EquipmentKitVersion
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.accounts.account_factories import make_staff
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.inventory.test_edit_role_matrix_invflows import may_act
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_lending]
EDIT = rbac.Action.EDIT_INVENTORY
ROUTES = ["list", "version", "publication", "archive"]
ROLES = [pytest.param(role, id=role.slug) for role in ROLE_CATALOG]


def kit_world(slug):
    space = live_space(slug, MODULE_KEYS)
    manager = make_staff(space, username=f"{slug}-mgr", access_status="active")
    product = make_product(space)
    lines = [{"product_id": product.pk, "kind": "returnable", "quantity_per_person": 1}]
    template, version = create_template(actor=manager, makerspace_id=space.pk, name="Kit", lines=lines)
    return space, manager, template, version.lines


def url_and_body(route, space, template, lines, *, valid):
    kwargs = {"makerspace_id": space.pk}
    if route != "list":
        kwargs["kit_id"] = template.pk
    url = reverse(f"hardware_requests:equipment-kit-{route}", kwargs=kwargs)
    if not valid:
        return url, {}
    return url, {
        "list": {"name": "Second kit", "lines": lines},
        "version": {"expected_revision": template.revision, "name": "Kit v2", "lines": lines},
        "publication": {"expected_revision": template.revision, "published_for_contexts": True},
        "archive": {"expected_revision": template.revision, "archived": True},
    }[route]


def state():
    return (list(EquipmentKitTemplate.objects.order_by("pk").values()), EquipmentKitVersion.objects.count(),
            AuditLog.objects.count())


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("route", ROUTES)
def test_every_catalogue_role_gets_exactly_its_authority_on_every_kit_write(role, route, native):
    space, _, template, lines = kit_world(f"kit-{role.slug}"[:40])
    actor = staff_account(space, f"kit-actor-{role.slug}"[:40], role.slug)
    client = role_client(actor, space, native, role.slug == "member")
    allowed = may_act(role, EDIT)
    url, body = url_and_body(route, space, template, lines, valid=allowed)
    before = state()
    response = client.post(url, body, format="json")
    if allowed:
        assert response.status_code == (201 if route in {"list", "version"} else 200), response.data
        assert state() != before
        return
    # Staff standing without the action: 403 (593/733). A plain web member has no staff standing: 404. A native member
    # grant keeps the authentication layer's 403.
    assert response.status_code == (403 if native or role.slug != "member" else 404), (role.slug, route, response.data)
    assert state() == before


@pytest.mark.parametrize("route", ROUTES)
def test_anonymous_is_refused_on_every_kit_write_and_nothing_changes(route):
    from rest_framework.test import APIClient
    space, _, template, lines = kit_world("kit-anon")
    url, body = url_and_body(route, space, template, lines, valid=True)
    before = state()
    response = APIClient().post(url, body, format="json")
    assert response.status_code == 401
    assert state() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_a_new_version_of_an_archived_kit_is_kept_and_the_kit_stays_archived(native):
    space, manager, template, lines = kit_world("kit-arch-version")
    EquipmentKitTemplate.objects.filter(pk=template.pk).update(archived=True)
    template.refresh_from_db()
    url, body = url_and_body("version", space, template, lines, valid=True)
    response = client_for(manager, space, native).post(url, body, format="json")
    assert response.status_code == 201, response.data
    template.refresh_from_db()
    assert (template.archived, template.current_version, template.revision, template.name) == (True, 2, 2, "Kit v2")
    assert AuditLog.objects.filter(action="inventory.equipment_kit_version_created", target_id=str(template.pk)).count() == 1


def test_publishing_an_archived_kit_flags_it_but_it_stays_archived_and_hidden():
    space, manager, template, lines = kit_world("kit-arch-publish")
    EquipmentKitTemplate.objects.filter(pk=template.pk).update(archived=True)
    template.refresh_from_db()
    url, body = url_and_body("publication", space, template, lines, valid=True)
    response = client_for(manager, space, False).post(url, body, format="json")
    assert response.status_code == 200, response.data
    template.refresh_from_db()
    assert (template.archived, template.published_for_contexts, template.revision) == (True, True, 2)
    # Archived kits are never offered to contexts: the contextual and public selectors both filter template__archived=False.
    assert not EquipmentKitVersion.objects.filter(
        template__makerspace=space, template__published_for_contexts=True, template__archived=False).exists()


def test_archiving_twice_is_idempotent_and_restoring_advances_the_revision_once():
    space, manager, template, lines = kit_world("kit-arch-twice")
    client = client_for(manager, space, False)
    url, body = url_and_body("archive", space, template, lines, valid=True)
    assert client.post(url, body, format="json").status_code == 200
    template.refresh_from_db()
    revision, audits = template.revision, AuditLog.objects.filter(action="inventory.equipment_kit_changed").count()
    again = client.post(url, {"expected_revision": revision, "archived": True}, format="json")
    assert again.status_code == 200 and again.data["archived"] is True
    template.refresh_from_db()
    assert template.revision == revision
    assert AuditLog.objects.filter(action="inventory.equipment_kit_changed").count() == audits
    restored = client.post(url, {"expected_revision": revision, "archived": False}, format="json")
    assert restored.status_code == 200 and restored.data["archived"] is False
    template.refresh_from_db()
    assert (template.archived, template.revision) == (False, revision + 1)


@pytest.mark.parametrize("route", ["version", "publication", "archive"])
def test_a_stale_revision_is_a_typed_409_and_changes_nothing_for_every_route(route):
    space, manager, template, lines = kit_world(f"kit-stale-{route}")
    url, body = url_and_body(route, space, template, lines, valid=True)
    body["expected_revision"] = template.revision + 5
    before = state()
    response = client_for(manager, space, False).post(url, body, format="json")
    assert (response.status_code, response.data["code"]) == (409, "revision_changed")
    assert state() == before


def test_the_old_scope_first_lookup_is_the_stubbed_twin_that_answers_404_to_staff_without_the_action(monkeypatch):
    """Stubbed twin of the pre-fix `_maker` (decision 1135: never revert the shared file): scope first, so the space is
    hidden from a standing staff member. The role sweep above is red against it and green against the real lookup."""
    from django.shortcuts import get_object_or_404

    from apps.inventory import equipment_kit_views as views
    from apps.makerspaces.models import Makerspace

    def old_maker(request, makerspace_id, action):
        rows = rbac.scope_by_action(request.user, action, Makerspace.objects.all(), field="id")
        maker = get_object_or_404(rows, pk=makerspace_id)
        views.require_module(maker, "staff_admin")
        views.require_action(request.user, action, maker.pk)
        return maker

    space, _, template, lines = kit_world("kit-twin")
    actor = staff_account(space, "kit-twin-tech", "technician")
    url, body = url_and_body("archive", space, template, lines, valid=False)
    assert client_for(actor, space, False).post(url, body, format="json").status_code == 403
    monkeypatch.setattr(views, "_maker", old_maker)
    assert client_for(actor, space, False).post(url, body, format="json").status_code == 404

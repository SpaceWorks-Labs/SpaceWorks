"""GAP-LEND2 (decisions 1150/1169): the inventory image routes and the space legal page x every role, plus the
archived-product state and foreign == missing. Storage is the same double the existing image tests use.

Authority is read from ``ROLE_CATALOG``. Refused roles send an INVALID body: a 400 would prove the route validated
before it authorized, which is a defect (authorize first), never a contract.
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.inventory.models import InventoryProduct
from apps.makerspaces.models import Makerspace
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.accounts.account_factories import make_staff
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.inventory.test_edit_role_matrix_invflows import may_act
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for
from tests.return_helpers import make_product
from tests.test_public_images import mock_public_storage

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory]
ROLES = [pytest.param(role, id=role.slug) for role in ROLE_CATALOG]
METHODS = ["post", "put", "delete"]


def refusal(role, native):
    """Object route: staff role without the action 403; plain web member (no staff standing) 404; native member 403."""
    return 403 if native or role.slug != "member" else 404


def image_request(method, space, product, *, valid):
    url = reverse("admin-inventory-image", args=[product.pk])
    if not valid:
        return url, {}
    return url, {"post": {"content_type": "image/png", "filename": "tool.png"},
                 "put": {"object_key": f"items/{space.pk}/{product.pk}.png"}, "delete": None}[method]


def send(client, method, url, body):
    return getattr(client, method)(url, body, format="json") if body is not None else getattr(client, method)(url)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("method", METHODS)
def test_every_catalogue_role_gets_exactly_its_authority_on_the_inventory_image_routes(role, method, native, monkeypatch):
    mock_public_storage(monkeypatch)
    space = live_space(f"img-{role.slug}"[:40], MODULE_KEYS)
    product = make_product(space, image_key=f"items/{space.pk}/old.png" if method == "delete" else "")
    actor = staff_account(space, f"img-actor-{role.slug}"[:40], role.slug)
    client = role_client(actor, space, native, role.slug == "member")
    allowed = may_act(role, rbac.Action.EDIT_INVENTORY)
    url, body = image_request(method, space, product, valid=allowed)
    audits = AuditLog.objects.count()
    response = send(client, method, url, body)
    product.refresh_from_db()
    if allowed:
        assert response.status_code == {"post": 201, "put": 200, "delete": 200}[method], response.data
        return
    assert response.status_code == refusal(role, native), (role.slug, method, response.data)
    assert product.image_key == (f"items/{space.pk}/old.png" if method == "delete" else "")
    assert AuditLog.objects.count() == audits


@pytest.mark.parametrize("method", METHODS)
def test_anonymous_is_refused_on_the_inventory_image_routes(method):
    space = live_space("img-anon", MODULE_KEYS)
    product = make_product(space)
    url, body = image_request(method, space, product, valid=True)
    assert send(APIClient(), method, url, body).status_code == 401


@pytest.mark.parametrize("method", METHODS)
def test_a_foreign_product_answers_exactly_like_a_missing_one(method, monkeypatch):
    mock_public_storage(monkeypatch)
    space, other = live_space("img-own", MODULE_KEYS), live_space("img-other", MODULE_KEYS)
    foreign_product = make_product(other, image_key=f"items/{other.pk}/keep.png")
    manager = make_staff(space, username="img-own-mgr", access_status="active")
    client = client_for(manager, space, False)
    url, body = image_request(method, other, foreign_product, valid=True)
    missing_url = reverse("admin-inventory-image", args=[foreign_product.pk + 100000])
    foreign, missing = send(client, method, url, body), send(client, method, missing_url, body)
    assert (foreign.status_code, foreign.data) == (missing.status_code, missing.data) and foreign.status_code == 404
    foreign_product.refresh_from_db()
    assert foreign_product.image_key == f"items/{other.pk}/keep.png"


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_an_archived_product_takes_an_image_and_clears_it_with_audit_and_stays_archived(native, monkeypatch):
    mock_public_storage(monkeypatch)
    space = live_space("img-archived", MODULE_KEYS)
    manager = make_staff(space, username="img-archived-mgr", access_status="active")
    client = client_for(manager, space, native)
    product = make_product(space, is_archived=True)
    url = reverse("admin-inventory-image", args=[product.pk])
    assert client.post(url, {"content_type": "image/png", "filename": "a.png"}, format="json").status_code == 201
    key = f"items/{space.pk}/archived.png"
    attached = client.put(url, {"object_key": key}, format="json")
    assert attached.status_code == 200 and attached.data["image_key"] == key
    cleared = client.delete(url)
    assert cleared.status_code == 200 and cleared.data["image_key"] == ""
    product.refresh_from_db()
    assert (product.is_archived, product.image_key) == (True, "")
    actions = list(AuditLog.objects.filter(target_id=str(product.pk)).order_by("pk").values_list("action", flat=True))
    assert actions == ["inventory.image_attached", "inventory.image_cleared"]


# ---------------------------------------------------------------- the space legal page (PUT)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("role", ROLES)
def test_every_catalogue_role_gets_exactly_its_authority_on_the_space_legal_page(role, native):
    space = live_space(f"legal-{role.slug}"[:40], MODULE_KEYS)
    actor = staff_account(space, f"legal-actor-{role.slug}"[:40], role.slug)
    client = role_client(actor, space, native, role.slug == "member")
    allowed = may_act(role, rbac.Action.MANAGE_MAKERSPACE)
    url = reverse("admin-makerspace-legal-page", kwargs={"makerspace_id": space.pk, "slug": "terms"})
    audits = AuditLog.objects.count()
    response = client.put(url, {"markdown": "# Our terms"} if allowed else {}, format="json")
    space = Makerspace.objects.get(pk=space.pk)
    if allowed:
        assert response.status_code == 200 and response.data["source"] == "space", response.data
        assert space.branding_config["legal_pages"]["terms"]["markdown"] == "# Our terms"
        return
    # Staff without the action get 403 (593, 733); a member in the browser is told nothing (481/494).
    expected = 404 if role.slug == "member" and not native else 403
    assert response.status_code == expected, (role.slug, response.data)
    assert "legal_pages" not in (space.branding_config or {})
    assert AuditLog.objects.count() == audits


def test_anonymous_is_refused_on_the_space_legal_page():
    space = live_space("legal-anon", MODULE_KEYS)
    url = reverse("admin-makerspace-legal-page", kwargs={"makerspace_id": space.pk, "slug": "terms"})
    assert APIClient().put(url, {"markdown": "x"}, format="json").status_code == 401
    assert InventoryProduct.objects.count() == 0

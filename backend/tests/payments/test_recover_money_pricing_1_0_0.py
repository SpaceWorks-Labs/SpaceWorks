"""RECOVER-MONEY (decision 1217): price discounts and overrides in each state, role and tenancy situation (exact codes)."""
import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.payments.models import PriceDiscount, PriceOverride
from tests.accounts.account_factories import make_staff
from tests.payments.account_helpers import make_payer
from tests.payments.pricing.helpers import client, pricing_space
from tests.return_helpers import make_product, make_space

pytestmark = pytest.mark.django_db

NOBODY = 987654
DENIED, GONE, ANON = (403, "permission_denied"), (404, "not_found"), (401, "not_authenticated")
FAMILIES = ("inventory_manager", "handover", "machine_manager", "event_manager")


def _code(response):
    body = response.json() if response.content else {}
    return response.status_code, body.get("code") if isinstance(body, dict) else None


def _world(slug):
    space, _ = pricing_space(slug, "charges.discounts")
    other = make_space(f"{slug}-o")
    return {
        "other": other,
        "space": space, "base": f"/api/v1/admin/makerspace/{space.pk}/pricing",
        "manager": make_staff(space, username=f"{slug}-m", password="x"),
        "foreign": make_staff(other, username=f"{slug}-f", password="x"),
        "families": {s: make_staff(space, username=f"{slug}-{s}", password="x", role_slug=s) for s in FAMILIES},
        "payer": make_payer(f"{slug}-p", space),
    }


def _discount(world, name="Members 10%"):
    made = client(world["manager"]).post(f"{world['base']}/discounts", {
        "name": name, "audience": "all_members", "percent_bps": 1000}, format="json")
    assert made.status_code == 201, made.content
    return PriceDiscount.objects.get(pk=made.json()["id"])


def _refusals(world, method, url, body):
    audits = AuditLog.objects.count()
    seen = {slug: _code(getattr(client(person), method)(url, body, format="json")) for slug, person in world["families"].items()}
    seen["payer"] = _code(getattr(client(world["payer"]), method)(url, body, format="json"))
    seen["signed out"] = _code(getattr(APIClient(), method)(url, body, format="json"))
    assert seen == {**{slug: DENIED for slug in FAMILIES}, "payer": GONE, "signed out": ANON}, seen
    assert AuditLog.objects.count() == audits


def _foreign_equals_missing(world, method, url, ghost, body):
    real = getattr(client(world["foreign"]), method)(url, body, format="json")
    none = getattr(client(world["foreign"]), method)(ghost, body, format="json")
    assert (real.status_code, real.content) == (none.status_code, none.content) and _code(real) == GONE


def test_discount_create_roles_and_tenancy():
    world = _world("rcm-pd-c")
    base = f"/api/v1/admin/makerspace/{world['space'].pk}/pricing"
    url = f"{base}/discounts"
    body = {"name": "Members 10%", "audience": "all_members", "percent_bps": 1000}
    _refusals(world, "post", url, body)
    assert not PriceDiscount.objects.filter(makerspace=world["space"]).exists()
    _foreign_equals_missing(world, "post", url, f"/api/v1/admin/makerspace/{NOBODY}/pricing/discounts", body)
    assert client(world["manager"]).post(url, body, format="json").status_code == 201


def test_discount_edit_and_archive_by_state_role_and_tenancy():
    world = _world("rcm-pd-e")
    rule = _discount(world)
    base = f"/api/v1/admin/makerspace/{world['space'].pk}/pricing"
    url, ghost = f"{base}/discounts/{rule.pk}", f"{base}/discounts/{NOBODY}"
    _refusals(world, "patch", url, {"name": "Hacked"})
    _foreign_equals_missing(world, "patch", url, ghost, {"name": "Hacked"})
    assert PriceDiscount.objects.get(pk=rule.pk).name == "Members 10%"
    assert _code(client(world["manager"]).patch(ghost, {"name": "x"}, format="json")) == GONE
    live = client(world["manager"]).patch(url, {"name": "Members 15%", "percent_bps": 1500}, format="json")
    assert live.status_code == 200, live.content
    assert PriceDiscount.objects.get(pk=rule.pk).percent_bps == 1500
    assert AuditLog.objects.filter(action="pricing.discount_updated", target_id=str(rule.pk)).count() == 1

    archive, ghost_archive = f"{base}/discounts/{rule.pk}/archive", f"{base}/discounts/{NOBODY}/archive"
    _refusals(world, "post", archive, {})
    _foreign_equals_missing(world, "post", archive, ghost_archive, {})
    assert PriceDiscount.objects.get(pk=rule.pk).archived_at is None
    assert client(world["manager"]).post(archive, {}, format="json").status_code == 200
    closed = PriceDiscount.objects.get(pk=rule.pk)
    assert closed.archived_at is not None and closed.is_active is False

    # closed: a second archive changes nothing (one audit row); an edit is the typed refusal and writes nothing
    assert client(world["manager"]).post(archive, {}, format="json").status_code == 200
    assert AuditLog.objects.filter(action="pricing.discount_archived", target_id=str(rule.pk)).count() == 1
    refused = client(world["manager"]).patch(url, {"name": "Late"}, format="json")
    assert refused.status_code == 400, refused.content
    assert PriceDiscount.objects.get(pk=rule.pk).archived_at == closed.archived_at
    assert PriceDiscount.objects.get(pk=rule.pk).name == "Members 15%"


def test_price_override_tenancy_with_a_home_control():
    world = _world("rcm-pd-o")
    space = world["space"]
    product, foreign_product = make_product(space), make_product(world["other"])
    base = f"/api/v1/admin/makerspace/{space.pk}/pricing"
    url = f"{base}/overrides/inventory_product/{product.pk}"
    body = {"component": "rental_per_day", "mode": "custom", "amount": "3.00"}
    audits = AuditLog.objects.count()
    seen = {slug: _code(client(person).put(url, body, format="json")) for slug, person in world["families"].items()
            if slug != "inventory_manager"}
    # the item belongs to inventory: handover and events hold standing but not the action (403); the machine area
    # owns a different domain, so it never learns the item exists (404)
    assert seen == {"handover": DENIED, "machine_manager": GONE, "event_manager": DENIED}, seen
    assert not PriceOverride.objects.filter(makerspace=space).exists() and AuditLog.objects.count() == audits
    real = client(world["foreign"]).put(url, body, format="json")
    none = client(world["foreign"]).put(f"{base}/overrides/inventory_product/{NOBODY}", body, format="json")
    assert (real.status_code, real.content) == (none.status_code, none.content)
    assert client(world["manager"]).put(f"{base}/overrides/inventory_product/{foreign_product.pk}",
                                        body, format="json").status_code == 404
    home = client(world["manager"]).put(url, body, format="json")
    assert home.status_code == 200, home.content
    assert PriceOverride.objects.get(product=product, component="rental_per_day").amount == 3

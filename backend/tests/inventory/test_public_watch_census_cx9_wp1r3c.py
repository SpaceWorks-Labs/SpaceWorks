"""Watch methods from the resolver, every built-in principal, replay and owner isolation."""
import pytest
from django.urls import reverse

from apps.inventory.models_watch import InventoryWatch
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.accounts.account_factories import make_membership
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.inventory.qr_census_support_cx9_wp1r3c import (
    PUBLIC_CASES, actions, audit_cursor, operations, rows, world,
)
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import send

pytestmark = [pytest.mark.django_db, pytest.mark.area_public_inventory]
WATCH_OPS = tuple(op for op in operations("public") if op[0] == "public-inventory-watch")


def snapshot():
    return rows(), list(InventoryWatch.objects.order_by("pk").values())


def setup(native):
    space, owner, client, product, _, _ = world(native)
    make_membership(owner, space)
    product.available_quantity, product.issued_quantity = 0, product.total_quantity
    product.save(update_fields=["available_quantity", "issued_quantity"])
    url = reverse("v1:public-inventory-watch", kwargs={"makerspace_slug": space.slug, "pk": product.pk})
    watch = InventoryWatch.objects.create(makerspace=space, product=product, user=owner)
    return space, owner, client, product, url, watch


def test_each_public_operation_and_watch_method_has_a_census_case():
    assert set(operations("public")) == PUBLIC_CASES
    assert {method for _, method in WATCH_OPS} == {"GET", "POST", "DELETE"}


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", WATCH_OPS)
def test_watch_authority_comes_from_membership_for_every_builtin_role_and_is_owner_scoped(native, operation):
    space, owner, _, product, url, kept = setup(native)
    kept_row = InventoryWatch.objects.filter(pk=kept.pk).values().get()
    for index, role in enumerate(ROLE_CATALOG):
        actor = staff_account(space, f"r3c-watch-role-{index}", role.slug)
        if role.slug != "member":
            make_membership(actor, space)
        client = role_client(actor, space, native, role.slug == "member")
        if operation[1] == "DELETE":
            InventoryWatch.objects.create(makerspace=space, product=product, user=actor)
        cursor = audit_cursor()
        if operation[1] == "GET":
            before = snapshot()
            with no_domain_writes():
                response = send(client, "GET", url)
            assert response_pair(response) == (200, None)
            assert response.data == {"subscribed": False}
            assert response.headers["Cache-Control"] == "private, no-store"
            assert snapshot() == before
            continue
        for attempt in range(2):
            response = send(client, operation[1], url)
            assert response_pair(response) == (200 if operation[1] == "POST" else 204, None)
            if operation[1] == "POST":
                assert response.data == {"subscribed": True}
            assert InventoryWatch.objects.filter(product=product, user=actor).count() == (operation[1] == "POST")
            assert actions(cursor) == ["inventory.watch_subscribed" if operation[1] == "POST" else "inventory.watch_unsubscribed"]
            assert InventoryWatch.objects.filter(pk=kept.pk).values().get() == kept_row


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", WATCH_OPS)
@pytest.mark.parametrize("state", ["restricted", "suspended", "revoked_membership"])
def test_every_watch_method_refuses_ineligible_principals_and_preserves_existing_owners(native, operation, state):
    from apps.makerspaces.models import MakerspaceMembership
    space, owner, client, product, url, kept = setup(native)
    if state in {"restricted", "suspended"}:
        owner.access_status = state
        owner.save(update_fields=["access_status"])
    else:
        MakerspaceMembership.objects.filter(user=owner, makerspace=space).update(status="revoked")
    before = snapshot()
    with no_domain_writes():
        response = send(client, operation[1], url)
    assert response_pair(response) == (
        (401, f"account_{state}") if native and state in {"restricted", "suspended"}
        else (403, "membership_required"))
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", WATCH_OPS)
@pytest.mark.parametrize("field", ["is_public", "is_archived"])
def test_watch_product_publication_hides_each_operation_before_mutation(native, operation, field):
    space, owner, client, product, url, kept = setup(native)
    setattr(product, field, field == "is_archived")
    product.save(update_fields=[field])
    before = snapshot()
    with no_domain_writes():
        response = send(client, operation[1], url)
    assert response_pair(response) == (404, "not_found")
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True])
def test_watch_rearming_and_hostile_body_do_not_change_destination_or_other_owners(native):
    from datetime import timedelta
    from django.utils import timezone
    from unittest.mock import patch
    space, owner, client, product, url, watch = setup(native)
    now = timezone.now()
    InventoryWatch.objects.filter(pk=watch.pk).update(ready_at=now - timedelta(hours=1), notified_at=now)
    before = snapshot()
    with no_domain_writes():
        response = send(client, "POST", url, {"email": "attacker@example.test", "user_id": owner.pk + 1})
    assert response_pair(response) == (400, None)
    assert response.data == {"non_field_errors": ["No contact details or other fields are accepted."]}
    assert snapshot() == before
    cursor = audit_cursor()
    with patch("apps.inventory.notify_me.timezone.now", return_value=now):
        response = send(client, "POST", url)
    assert response_pair(response) == (200, None)
    assert response.data == {"subscribed": True}
    watch.refresh_from_db()
    assert (watch.user_id, watch.ready_at, watch.notified_at, watch.created_at) == (owner.pk, None, None, now)
    assert actions(cursor) == ["inventory.watch_subscribed"]
    assert InventoryWatch.objects.filter(product=product).count() == 1


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", WATCH_OPS)
def test_watch_independence_of_member_account_and_event_modules_does_not_grant_membership(native, operation):
    from tests.modules.test_switch_matrix_objects_rest_support import switch
    space, owner, client, product, url, kept = setup(native)
    before = snapshot()
    for key in ("member_accounts", "events", "guest_handover", "devices"):
        original = switch(space, key)
        for disabled in (True, False):
            if not disabled:
                switch(space, key, original=original)
            with rolled_back():
                response = send(client, operation[1], url)
                assert response_pair(response) == (204 if operation[1] == "DELETE" else 200, None)
                if operation[1] != "DELETE":
                    assert response.data == {"subscribed": True}
            assert snapshot() == before

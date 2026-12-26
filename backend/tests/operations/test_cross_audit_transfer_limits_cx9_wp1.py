"""CX9 WP1: HTTP/control share the monthly transfer allowance, without partial moves."""
import pytest
from django.test import Client
from django.urls import reverse

from apps.boxes.models import Box
from apps.operations.models import StockTransfer
from tests.accounts.reauth_helpers import force_recent_control_login
from tests.limits_0120.admin_capacity_helpers_cx7 import form_errors
from tests.modules.switch_matrix_object_helpers import object_world, response_pair
from tests.operations.route_support_cx11b_g4 import snapshot
from tests.r2_superadmin_local.helpers import superadmin
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_stock_transfers]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("first,second", [("api", "control"), ("control", "api"), ("control", "control")])
def test_monthly_last_slot_is_shared_by_control_and_http_creators(native, first, second, settings):
    settings.MANAGED_PLANS_ENABLED = False
    space, client, objects = object_world(native)
    source = objects["box"]
    destination = Box.objects.create(makerspace=space, label="Monthly target")
    product = make_product(space, box=source, total_quantity=4, available_quantity=4)
    baseline = StockTransfer.objects.filter(makerspace=space).count()
    space.resource_limit_overrides = {"stock_transfers_monthly": baseline + 1}
    space.save(update_fields=["resource_limit_overrides"])
    control = Client()
    force_recent_control_login(control, superadmin("wp1-monthly-root"))
    # RLS audits the first use of the platform_console capability in a process.
    # Prove that security event before measuring a quota refusal's zero writes.
    from apps.audit.models import AuditLog
    from apps.tenant_rls.capabilities import reset_sampling
    reset_sampling()
    audit_ids = list(AuditLog.objects.values_list("pk", flat=True))
    assert control.get(reverse("admin:operations_stocktransfer_add")).status_code == 200
    security_audit = AuditLog.objects.exclude(pk__in=audit_ids).get()
    assert security_audit.action == "rls.capability_used"
    assert security_audit.meta == {
        "capability": "platform_console", "path": "/control/", "actor_kind": "superadmin"}
    def create(surface):
        if surface == "control":
            return control.post(reverse("admin:operations_stocktransfer_add"), {
                "source_makerspace": space.pk, "destination_makerspace": space.pk,
                "source_container": source.pk, "destination_container": destination.pk,
                "product": product.pk, "quantity": 1, "reason": "Monthly move"})
        return client.post(reverse("stock-transfers", args=[space.pk]), {
            "source_container_id": source.pk, "destination_container_id": destination.pk,
            "reason": "Monthly move", "lines": [{"product_id": product.pk, "quantity": 1}]}, format="json")
    admitted = create(first)
    assert admitted.status_code == (302 if first == "control" else 201)
    product.refresh_from_db()
    assert (product.available_quantity, product.total_quantity) == (3, 3)
    assert StockTransfer.objects.filter(makerspace=space).count() == baseline + 1
    before = snapshot()
    refused = create(second)
    if second == "control":
        assert refused.status_code == 200
        assert [code for code, _ in form_errors(refused.context["form"])] == ["stock_transfers_monthly_quota_reached"]
    else:
        assert response_pair(refused) == (409, "stock_transfers_monthly_quota_reached")
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("operation", ["list", "detail", "intra", "cross"])
@pytest.mark.parametrize("slug", ["space_manager", "inventory_manager", "machine_manager", "event_manager",
    "booking_manager", "handover", "technician", "shop_manager", "fundraising", "member"])
def test_transfer_methods_distinguish_inventory_read_edit_and_platform_authority(native, operation, slug):
    from apps.audit.models import AuditLog
    from tests.fixed_roles.helpers import staff_account
    from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
    from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
    from tests.return_helpers import make_space
    space, _, objects = object_world(native)
    actor = staff_account(space, "wp1-transfer-role", slug)
    client = role_client(actor, space, native, slug == "member")
    row = objects["transfer"]
    source = objects["box"]
    destination = Box.objects.create(makerspace=space, label="Destination")
    product = make_product(space, box=source)
    url = reverse("stock-transfer-detail", args=[row.pk]) if operation == "detail" else reverse("stock-transfers", args=[space.pk])
    body = {"source_container_id": source.pk, "destination_container_id": destination.pk,
            "reason": "Move stock", "lines": [{"product_id": product.pk, "quantity": 2}]}
    if operation == "cross":
        body["destination_makerspace_id"] = make_space("wp1-role-destination").pk
        body.pop("destination_container_id")
    method = "GET" if operation in {"list", "detail"} else "POST"
    roles = {"space_manager", "inventory_manager"} | ({"handover"} if method == "GET" else set())
    before, audits = snapshot(), AuditLog.objects.count()
    if slug not in roles or operation == "cross":
        member_detail = slug == "member" and operation == "detail"
        with no_domain_writes():
            response = getattr(client, method.lower())(url, {} if method == "GET" else body, format="json")
            if member_detail:
                missing_pk = row.pk + 100_000
                assert not StockTransfer.objects.filter(pk=missing_pk).exists()
                missing = client.get(reverse("stock-transfer-detail", args=[missing_pk]), format="json")
        # 733/1080: a web member gets the uniform 404. 734/1231 retain the uniform native member 403.
        # 593 governs staff with standing who lack the action.
        expected = (404, "not_found") if slug == "member" and not native else (403, "permission_denied")
        assert response_pair(response) == expected
        if member_detail:
            assert response_pair(missing) == expected
            assert response.content == missing.content
        assert snapshot() == before
        return
    response = getattr(client, method.lower())(url, {} if method == "GET" else body, format="json")
    assert response_pair(response) == (201 if operation == "intra" else 200, None)
    if method == "GET":
        if operation == "list":
            assert [item["id"] for item in response.data["results"]] == [row.pk]
        else:
            assert (response.data["id"], response.data["reason"]) == (row.pk, "Retained transfer")
        assert snapshot() == before
    else:
        moved = StockTransfer.objects.get(pk=response.data["id"])
        product.refresh_from_db()
        assert (product.available_quantity, product.total_quantity) == (8, 8)
        line = moved.lines.get()
        assert (line.product_id, line.quantity, moved.created_by_id) == (product.pk, 2, actor.pk)
        assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ["stock_transfer.applied"]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("target", ["asset", "product"])
def test_foreign_transfer_line_rolls_back_transfer_and_every_quantity(native, target):
    from apps.inventory.models import InventoryAsset
    from tests.return_helpers import make_space
    space, client, _ = object_world(native)
    foreign = make_space("wp1-transfer-foreign")
    product = make_product(foreign)
    asset = InventoryAsset.objects.create(makerspace=foreign, product=product, asset_tag="Foreign unit")
    before = snapshot()
    response = client.post(reverse("stock-transfers", args=[space.pk]), {
        "reason": "Foreign body substitution", "lines": [{f"{target}_id": asset.pk if target == "asset" else product.pk,
                                                               "quantity": 1}]}, format="json")
    assert response.status_code == 400
    assert response.data == {f"{target}_id": "Select an item in this makerspace."}
    assert snapshot() == before


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_control_and_http_race_for_one_monthly_slot_with_exact_loser(native, settings):
    from django.db import connection
    from apps.audit.models import AuditLog
    from tests.makerspaces.test_daily_delivery_creator_races_cx7 import race
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    settings.MANAGED_PLANS_ENABLED = False
    space, client, objects = object_world(native)
    source = objects["box"]
    product = make_product(space, box=source, total_quantity=4, available_quantity=4)
    destinations = [Box.objects.create(makerspace=space, label=f"Race target {i}") for i in range(2)]
    baseline = StockTransfer.objects.filter(makerspace=space).count()
    space.resource_limit_overrides = {"stock_transfers_monthly": baseline + 1}
    space.save(update_fields=["resource_limit_overrides"])
    control = Client()
    force_recent_control_login(control, superadmin("wp1-monthly-race-root"))
    def create(index):
        if index == 0:
            response = control.post(reverse("admin:operations_stocktransfer_add"), {
                "source_makerspace": space.pk, "destination_makerspace": space.pk,
                "source_container": source.pk, "destination_container": destinations[0].pk,
                "product": product.pk, "quantity": 1, "reason": "Monthly race"})
            if response.status_code == 302:
                return "created"
            assert response.status_code == 200
            assert [code for code, _ in form_errors(response.context["form"])] == ["stock_transfers_monthly_quota_reached"]
        else:
            response = client.post(reverse("stock-transfers", args=[space.pk]), {
                "source_container_id": source.pk, "destination_container_id": destinations[1].pk,
                "reason": "Monthly race", "lines": [{"product_id": product.pk, "quantity": 1}]}, format="json")
            if response.status_code == 201:
                return "created"
            assert response_pair(response) == (409, "stock_transfers_monthly_quota_reached")
        return "stock_transfers_monthly_quota_reached"
    # Decision 543: this helper sets lock_timeout, bounds barrier/future waits,
    # and closes every extra connection in the worker's finally block.
    assert sorted(race(create)) == ["created", "stock_transfers_monthly_quota_reached"]
    assert StockTransfer.objects.filter(makerspace=space).count() == baseline + 1
    assert AuditLog.objects.filter(makerspace=space, action="stock_transfer.applied").count() == 1
    product.refresh_from_db()
    assert (product.available_quantity, product.total_quantity) == (3, 3)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("phase", ["previous_month", "boundary", "cancelled"])
def test_transfer_monthly_counter_uses_utc_inclusive_boundary_and_keeps_cancelled_usage(native, phase, settings):
    from datetime import timedelta
    from apps.managed_hosting.extra_quota_counters import month_start
    space, client, objects = object_world(native)
    settings.MANAGED_PLANS_ENABLED = False
    space.timezone = "Pacific/Auckland"
    space.resource_limit_overrides = {"stock_transfers_monthly": 1}
    space.save(update_fields=["timezone", "resource_limit_overrides"])
    start = month_start()
    StockTransfer.objects.filter(pk=objects["transfer"].pk).update(
        created_at=start - timedelta(microseconds=1) if phase == "previous_month" else start,
        status="cancelled" if phase == "cancelled" else "applied")
    product = make_product(space, box=objects["box"], total_quantity=4, available_quantity=4)
    destination = Box.objects.create(makerspace=space, label="UTC boundary target")
    body = {"source_container_id": objects["box"].pk, "destination_container_id": destination.pk,
            "reason": "UTC allowance", "lines": [{"product_id": product.pk, "quantity": 1}]}
    before = snapshot()
    response = client.post(reverse("stock-transfers", args=[space.pk]), body, format="json")
    if phase == "previous_month":
        assert response_pair(response) == (201, None)
        product.refresh_from_db()
        assert (product.total_quantity, product.available_quantity) == (3, 3)
        assert StockTransfer.objects.filter(makerspace=space, created_at__gte=start).count() == 1
        before = snapshot()
        response = client.post(reverse("stock-transfers", args=[space.pk]), body, format="json")
    assert response_pair(response) == (409, "stock_transfers_monthly_quota_reached")
    assert snapshot() == before

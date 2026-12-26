"""CX9 WP1: exact forbidden stocktake states, including replay after application."""
import pytest
from django.urls import reverse

from apps.operations.models import StocktakeSession
from tests.modules.switch_matrix_object_helpers import object_world, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import send, snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_stocktake]
STATES = [(operation, state, message) for operation, allowed, message in (
    ("stocktake-complete", {"counting"}, "Only counting stocktakes can be completed."),
    ("stocktake-approve", {"completed"}, "Only completed stocktakes can be approved."),
    ("stocktake-apply-adjustments", {"approved"}, "Only approved stocktakes can be applied."),
) for state in StocktakeSession.Status.values if state not in allowed]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("operation,state,message", STATES)
def test_stocktake_forbidden_state_has_exact_validation_body_and_no_write(native, operation, state, message):
    _, client, objects = object_world(native)
    row = objects["stocktake"]
    # Discipline admits the Space Manager as reviewer; legacy undisciplined
    # approval is separately superadmin-only and must not mask the state check.
    row.status, row.variance_threshold, row.approval_required = state, 0, True
    row.save(update_fields=["status", "variance_threshold", "approval_required"])
    before = snapshot()
    with no_domain_writes():
        response = send(client, "POST", reverse(operation, args=[row.pk]))
    # Wave D, CENSUS-D10-3: forbidden states have a typed conflict body.
    assert response_pair(response) == (409, "invalid_transition")
    assert response.data == {"detail": message, "code": "invalid_transition"}
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("operation", ["list", "detail", "create", "count", "resolve", "complete", "approve", "apply"])
@pytest.mark.parametrize("slug", ["space_manager", "inventory_manager", "machine_manager", "event_manager",
    "booking_manager", "handover", "technician", "shop_manager", "fundraising", "member"])
def test_stocktake_actions_use_exact_read_count_and_independent_approval_roles(native, operation, slug):
    from apps.audit.models import AuditLog
    from apps.boxes.models import QrCode
    from apps.operations.models import StocktakeLine, StocktakeLedgerEntry
    from tests.fixed_roles.helpers import staff_account
    from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
    from tests.return_helpers import make_product
    space, _, objects = object_world(native)
    actor = staff_account(space, "wp1-stocktake-role", slug)
    client = role_client(actor, space, native, slug == "member")
    row = objects["stocktake"]
    row.status = "completed" if operation == "approve" else "approved" if operation == "apply" else "counting"
    row.variance_threshold, row.approval_required = 1, True
    row.save(update_fields=["status", "variance_threshold", "approval_required"])
    product = make_product(space)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    if operation != "count":
        StocktakeLine.objects.create(stocktake=row, product=product, expected_quantity=10, counted_quantity=8, variance_quantity=-2)
    name = {"list": "stocktakes", "detail": "stocktake-detail", "create": "stocktakes",
            "count": "stocktake-count-lines", "resolve": "stocktake-resolve-scan", "complete": "stocktake-complete",
            "approve": "stocktake-approve", "apply": "stocktake-apply-adjustments"}[operation]
    url = reverse(name, args=[space.pk if name == "stocktakes" else row.pk])
    method, body = ("GET", {}) if operation in {"list", "detail"} else ("POST", {})
    if operation == "count":
        body = {"product_id": product.pk, "counted_quantity": 8}
    elif operation == "resolve":
        body = {"payload": qr.payload}
    elif operation == "create":
        body = {"notes": "New stocktake"}
    roles = {"space_manager", "inventory_manager"} | ({"handover"} if method == "GET" else set())
    before, audits = snapshot(), AuditLog.objects.count()
    allowed = slug in roles and not (operation in {"approve", "apply"} and slug == "inventory_manager")
    if not allowed:
        with no_domain_writes():
            response = send(client, method, url, body)
        # 593: every stocktake route resolves standing first, so a local role without the action is 403; only a browser
        # member (no STAFF standing at all) meets the 404 a missing id gets, on the routes that carry an id
        # (the list carries the space id). Creating answers 403 to whoever can see the space.
        concealed = slug == "member" and not native and operation != "create"
        assert response_pair(response) == ((404, "not_found") if concealed else (403, "permission_denied"))
        assert snapshot() == before
        return
    response = send(client, method, url, body)
    assert response_pair(response) == (201 if operation in {"create", "count"} else 200, None)
    actions = {"create": "stocktake.created", "count": "stocktake.line_counted", "complete": "stocktake.completed",
               "approve": "stocktake.approved", "apply": "stocktake.adjustments_applied"}
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ([actions[operation]] if operation in actions else [])
    if operation == "create":
        created = StocktakeSession.objects.get(pk=response.data["id"])
        assert (created.started_by_id, created.notes) == (actor.pk, "New stocktake")
    elif operation == "count":
        line = row.lines.get()
        assert (line.product_id, line.counted_quantity, line.variance_quantity) == (product.pk, 8, -2)
    elif operation in {"complete", "approve", "apply"}:
        row.refresh_from_db()
        assert row.status == {"complete": "completed", "approve": "approved", "apply": "applied"}[operation]
        if operation == "approve":
            assert row.approved_by_id == actor.pk
        elif operation == "apply":
            product.refresh_from_db()
            assert (product.available_quantity, product.total_quantity) == (8, 8)
            ledger = StocktakeLedgerEntry.objects.get(stocktake=row)
            assert (ledger.product_id, ledger.bucket, ledger.delta) == (product.pk, "available", -2)
    else:
        if operation == "list":
            assert [item["id"] for item in response.data["results"]] == [row.pk]
        elif operation == "detail":
            assert (response.data["id"], response.data["status"]) == (row.pk, "counting")
        else:
            assert response.data == {"type": "product", "product_id": product.pk, "name": product.name}
        assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_duplicate_count_line_does_not_duplicate_the_count_or_audit(native):
    from tests.return_helpers import make_product
    space, client, objects = object_world(native)
    row = objects["stocktake"]
    product = make_product(space)
    body = {"product_id": product.pk, "counted_quantity": 8, "notes": "Two absent"}
    url = reverse("stocktake-count-lines", args=[row.pk])
    first = send(client, "POST", url, body)
    assert response_pair(first) == (201, None)
    line = row.lines.get()
    assert (line.expected_quantity, line.counted_quantity, line.variance_quantity) == (10, 8, -2)
    before = snapshot()
    with no_domain_writes():
        second = send(client, "POST", url, body)
    assert second.status_code == 400
    assert second.data["code"] == "already_counted"
    assert snapshot() == before

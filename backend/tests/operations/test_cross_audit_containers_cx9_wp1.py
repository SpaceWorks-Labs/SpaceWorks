"""CX9 WP1: hierarchy cycles, parent substitution and retained kit moves."""
import pytest
from django.urls import reverse

from apps.boxes.models import Box
from tests.modules.switch_matrix_object_helpers import object_world, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import cycle, outsider, send, snapshot
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_containers]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("parent", ["self", "descendant", "foreign", "missing"])
def test_move_refuses_cycles_and_foreign_or_missing_parents_without_changes(native, parent):
    space, client, objects = object_world(native)
    row = objects["box"]
    child = Box.objects.create(makerspace=space, label="Child", parent=row)
    foreign = Box.objects.create(makerspace=make_space("wp1-container-foreign"), label="Foreign")
    pk = {"self": row.pk, "descendant": child.pk, "foreign": foreign.pk, "missing": 99999999}[parent]
    before = snapshot()
    with no_domain_writes():
        response = send(client, "POST", reverse("container-move", args=[row.pk]), {"parent_id": pk})
    if parent in {"self", "descendant"}:
        assert response.status_code == 400
        assert response.data == {"parent": ["A box cannot be its own ancestor."]}
    else:
        assert response_pair(response) == (404, "not_found")
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("key", ["containers", "loans.kit_checklist"])
def test_container_kit_move_restores_the_same_parent_and_components(native, key):
    space, client, objects = object_world(native)
    row = objects["box"]
    parent = Box.objects.create(makerspace=space, label="Parent")
    body = {"parent_id": parent.pk, "label": "Moved shelf", "kit_components": []}
    def check(response):
        row.refresh_from_db()
        assert (row.parent_id, row.label, row.kit_components) == (parent.pk, "Moved shelf", [])
        assert (response.data["id"], response.data["parent"]) == (row.pk, parent.pk)
    foreign = outsider(native)
    cycle(space, key, lambda: send(client, "POST", reverse("container-move", args=[row.pk]), body), check,
        off=(404, "feature_disabled" if "." in key else "module_disabled"), audit=("container.moved",),
        foreign=lambda: send(foreign, "POST", reverse("container-move", args=[row.pk]), body), foreign_native=native)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("operation", ["list", "create", "detail", "patch", "move", "contents", "history"])
@pytest.mark.parametrize("slug", ["space_manager", "inventory_manager", "machine_manager", "event_manager",
    "booking_manager", "handover", "technician", "shop_manager", "fundraising", "member",
    "handover+event_manager", "handover+inventory_manager"])
def test_each_container_method_has_exact_role_scope_and_denied_write_fence(native, operation, slug):
    from apps.audit.models import AuditLog
    from apps.boxes.models import QrCode
    from tests.fixed_roles.helpers import staff_account
    from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
    space, _, objects = object_world(native)
    row = objects["box"]
    actor = staff_account(space, "wp1-container-role", *slug.split("+"))
    client = role_client(actor, space, native, slug == "member")
    method = "POST" if operation in {"create", "move"} else "PATCH" if operation == "patch" else "GET"
    name = "containers" if operation in {"list", "create"} else "container-detail" if operation in {"detail", "patch"} else f"container-{operation}"
    url = reverse(name, args=[space.pk if name == "containers" else row.pk])
    body = {"label": "أدوات 🔧"} if method != "GET" else {}
    expected_roles = {"space_manager", "inventory_manager"} | ({"handover"} if method == "GET" else set())
    before, audits = snapshot(), AuditLog.objects.count()
    if not set(slug.split("+")) & expected_roles:
        with no_domain_writes():
            response = send(client, method, url, body)
        # 593: standing without the action is 403 on the gated routes (list/create/detail/patch/move/contents/history; detail/patch added by D07 r5 lane B).
        gated = name in {"containers", "container-detail", "container-move", "container-contents", "container-history"}
        # Decision 733: object-level 403 needs STAFF standing, so a plain web member gets the uniform 404 (gate_local_action, list and create too).
        member_object = slug == "member" and not native
        assert response_pair(response) == ((403, "permission_denied") if (gated or native and slug == "member") and not member_object else (404, "not_found"))
        assert snapshot() == before
        return
    response = send(client, method, url, body)
    assert response_pair(response) == (201 if operation == "create" else 200, None)
    if operation == "create":
        created = Box.objects.get(pk=response.data["id"])
        assert (created.makerspace_id, created.label) == (space.pk, "أدوات 🔧")
        assert QrCode.objects.filter(makerspace=space, target_type="box", target_id=created.pk).count() == 1
    elif operation in {"patch", "move"}:
        row.refresh_from_db()
        assert (row.pk, row.label) == (response.data["id"], "أدوات 🔧")
    else:
        if operation == "list":
            assert [item["id"] for item in response.data["results"]] == [row.pk]
        elif operation == "contents":
            assert (response.data["container"]["id"], response.data["products"],
                    response.data["assets"], response.data["children"]) == (row.pk, [], [], [])
        elif operation == "history":
            assert response.data == {"container": row.pk, "scans": []}
        else:
            assert response.data["id"] == row.pk
        assert snapshot() == before
    expected_actions = ["container.created"] if operation == "create" else ["container.updated"] if method != "GET" else []  # neither body changes the parent
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == expected_actions


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("operation", ["list", "create", "detail", "patch", "move", "contents", "history"])
@pytest.mark.parametrize("principal", ["foreign", "restricted", "suspended"])
@pytest.mark.parametrize("disabled", [False, True], ids=["module_on", "module_off"])
def test_all_container_methods_preserve_concealment_and_account_status_before_switch_disclosure(native, operation, principal, disabled):
    from tests.fixed_roles.helpers import staff_account
    from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
    from tests.modules.test_switch_matrix_objects_rest_support import switch
    space, _, objects = object_world(native)
    if principal == "foreign":
        client = outsider(native)
        expected = (403, "permission_denied") if native else (404, "not_found")
    else:
        actor = staff_account(space, "wp1-container-status", "space_manager")
        client = role_client(actor, space, native)
        actor.access_status = principal
        actor.save(update_fields=["access_status"])
        expected = (401, f"account_{principal}") if native else (403, "permission_denied")
    if disabled:
        switch(space, "containers")
    method = "POST" if operation in {"create", "move"} else "PATCH" if operation == "patch" else "GET"
    name = "containers" if operation in {"list", "create"} else "container-detail" if operation in {"detail", "patch"} else f"container-{operation}"
    url = reverse(name, args=[space.pk if name == "containers" else objects["box"].pk])
    before = snapshot()
    with no_domain_writes():
        response = send(client, method, url, {"label": "Attempted mutation"} if method != "GET" else {})
    assert response_pair(response) == expected
    assert snapshot() == before

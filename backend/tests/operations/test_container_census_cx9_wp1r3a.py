"""Every live hierarchy method: retained rows, switches, aliases and kit bounds."""
import pytest
from uuid import UUID
from django.urls import reverse

from apps.boxes.models import Box, BoxScan, QrCode, QrScanEvent
from apps.boxes.serializers import BoxSerializer
from apps.makerspaces.capabilities import FEATURES
from apps.operations.serializers import ContainerMoveSerializer
from tests.modules.switch_matrix_object_helpers import object_world, rolled_back
from tests.operations.census_support_cx9_wp1r3a import assert_cases, operations
from tests.operations.route_support_cx11b_g4 import cycle, send

pytestmark = [pytest.mark.django_db, pytest.mark.area_containers, pytest.mark.area_inventory]
LIVE = operations("apps.operations.views_containers")
CASES = {("containers", "GET"): "list", ("containers", "POST"): "create",
         ("container-detail", "GET"): "detail", ("container-detail", "PATCH"): "patch",
         ("container-move", "POST"): "move", ("container-contents", "GET"): "contents",
         ("container-history", "GET"): "history"}
KIT_WRITERS = {("containers", "POST"), ("container-detail", "PATCH"), ("container-move", "POST")}
COMPONENT = {"key": "00000000-0000-0000-0000-000000000001", "label": "Driver 工具", "quantity": 2}


def test_resolver_census_covers_every_container_method_and_role_proof():
    assert_cases(LIVE, CASES)
    from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import ROLES
    from apps.makerspaces.role_catalog import BUILTIN_ROLE_SLUGS
    assert set(ROLES) == set(BUILTIN_ROLE_SLUGS)
    assert set(CASES.values()) == {"list", "create", "detail", "patch", "move", "contents", "history"}
    # These exact operation labels drive both round-2 role/status matrices.
    from tests.operations import test_cross_audit_containers_cx9_wp1 as proofs
    for function in (proofs.test_each_container_method_has_exact_role_scope_and_denied_write_fence,
                     proofs.test_all_container_methods_preserve_concealment_and_account_status_before_switch_disclosure):
        marks = {mark.args[0]: mark.args[1] for mark in function.pytestmark if mark.name == "parametrize"}
        assert set(marks["operation"]) == set(CASES.values())
        assert set(marks["native"]) == {False, True}
    assert set(marks["principal"]) == {"foreign", "restricted", "suspended"}


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("key", ["containers", "loans.enabled"])
def test_every_container_operation_restores_real_rows_and_exact_audit(native, key):
    assert_cases(LIVE, CASES)
    space, client, objects = object_world(native)
    row = objects["box"]
    parent = Box.objects.create(makerspace=space, label="Parent")
    row.kit_components, row.parent = [COMPONENT], parent
    row.save(update_fields=["kit_components", "parent"])
    from apps.accounts.models import User
    actor = User.objects.get(username="sx-real-object-manager")
    qr = QrCode.objects.create(makerspace=space, target_type="box", target_id=row.pk)
    physical = BoxScan.objects.create(makerspace=space, box=row, actor=actor, context="issue")
    generic = QrScanEvent.objects.create(makerspace=space, qr_code=qr, actor=actor, context="inventory_check")
    for name, method in LIVE:
        with rolled_back():
            url = reverse(name, args=[space.pk if name == "containers" else row.pk])
            body = {"label": "Shelf 工具", "parent_id" if name == "container-move" else "parent": parent.pk}
            if method == "GET":
                body = {}
            action = "container.created" if method == "POST" and name == "containers" else "container.updated"

            def check(response):
                stored = Box.objects.get(pk=response.data["id"]) if method != "GET" else Box.objects.get(pk=row.pk)
                if method != "GET":
                    assert (stored.makerspace_id, stored.parent_id, stored.label) == (space.pk, parent.pk, "Shelf 工具")
                    assert stored.kit_components == ([] if name == "containers" else [COMPONENT])
                    assert Box.objects.filter(makerspace=space).count() == (3 if name == "containers" else 2)
                    if name == "containers":
                        assert QrCode.objects.filter(makerspace=space, target_type="box", target_id=stored.pk).count() == 1
                elif name == "containers":
                    assert sorted(item["id"] for item in response.data["results"]) == sorted([row.pk, parent.pk])
                elif name == "container-history":
                    assert response.data == {"container": row.pk, "scans": [
                        {"id": "qr:" + str(generic.pk), "source": "qr_scan_event", "context": "inventory_check",
                         "actor": actor.pk, "created_at": generic.created_at},
                        {"id": "box:" + str(physical.pk), "source": "box_scan", "context": "issue",
                         "actor": actor.pk, "created_at": physical.created_at}]}
                elif name == "container-contents":
                    assert response.data["container"]["id"] == row.pk
                    assert (response.data["products"], response.data["assets"], response.data["children"]) == ([], [], [])
                else:
                    assert response.data["id"] == row.pk
                assert Box.objects.get(pk=row.pk).kit_components == [COMPONENT]

            cycle(space, key, lambda: send(client, method, url, body), check,
                  on=(201 if (name, method) == ("containers", "POST") else 200, None),
                  audit=(action,) if method != "GET" else (), refusal_key="containers")


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_every_kit_writer_refuses_nonempty_definition_off_and_restores(native):
    assert {key for key, value in FEATURES.items() if value.parent_module == "containers"} == {"loans.kit_checklist"}
    assert KIT_WRITERS <= set(LIVE)
    space, client, objects = object_world(native)
    row = objects["box"]
    row.kit_components = [COMPONENT]
    row.save(update_fields=["kit_components"])
    for name, method in sorted(KIT_WRITERS):
        with rolled_back():
            url = reverse(name, args=[space.pk if name == "containers" else row.pk])
            body = {"kit_components": [COMPONENT], **({"label": "Kit 工具"} if name == "containers" else {})}

            def check(response):
                stored = Box.objects.get(pk=response.data["id"])
                assert stored.kit_components == [COMPONENT]
                assert response.data["kit_components"] == [COMPONENT]

            cycle(space, "loans.kit_checklist", lambda: send(client, method, url, body), check,
                  on=(201 if name == "containers" else 200, None), off=(404, "feature_disabled"),
                  audit=("container.created" if name == "containers" else "container.updated",))


def test_kit_definition_field_census_rejects_each_registered_bound_and_duplicate():
    field = BoxSerializer().fields["kit_components"]
    move = ContainerMoveSerializer().fields["kit_components"]
    assert (field.max_length, move.max_length) == (50, 50)
    fields = field.child.fields
    assert set(fields) == {"key", "label", "quantity"}
    cases = [("label", "x" * fields["label"].max_length, "x" * (fields["label"].max_length + 1), "max_length"),
             ("quantity", fields["quantity"].min_value, fields["quantity"].min_value - 1, "min_value"),
             ("quantity", fields["quantity"].max_value, fields["quantity"].max_value + 1, "max_value")]
    for serializer in (BoxSerializer, ContainerMoveSerializer):
        for key, valid, invalid, code in cases:
            assert serializer(data={"label": "Kit", "kit_components": [{**COMPONENT, key: valid}]}).is_valid()
            bad = serializer(data={"label": "Kit", "kit_components": [{**COMPONENT, key: invalid}]})
            assert bad.is_valid() is False
            assert bad.errors["kit_components"][0][key][0].code == code
        bad = serializer(data={"label": "Kit", "kit_components": [COMPONENT, COMPONENT]})
        assert bad.is_valid() is False
        assert [str(error) for error in bad.errors["kit_components"]] == ["Component keys must be unique."]
        unique = [{**COMPONENT, "key": str(UUID(int=i + 1))} for i in range(field.max_length)]
        assert serializer(data={"label": "Kit", "kit_components": unique}).is_valid()
        bad = serializer(data={"label": "Kit", "kit_components": [*unique, {**COMPONENT, "key": str(UUID(int=999))}]})
        assert bad.is_valid() is False
        assert bad.errors["kit_components"][0].code == "max_length"

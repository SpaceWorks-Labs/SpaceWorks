"""Real aggregate prerequisites and D09's opt-in document/peer constructor."""
from types import SimpleNamespace
from uuid import uuid4

import pytest

from tests.census.adapters.d09_factory import prepare_operation, seeded_world
from tests.census.adapters.d09_worlds import DomainWorlds
from tests.census.fixtures_census_D02 import seed_context


@pytest.fixture
def completion_seed():
    with seed_context(transactional=True):
        world = seeded_world()
        warm_browser(world.clients["browser"], world.actor)
        yield world


def warm_browser(client, actor):
    """Establish the real session-day row before measuring silent commands."""
    from django.urls import reverse
    from django.db import connection
    assert connection.get_autocommit() and not connection.in_atomic_block, "D11 HTTP needs committed setup (613)"
    response = client.get(reverse("auth-me"))
    assert (response.status_code, response.data.get("code")) == (200, None), response.data
    assert response.data["id"] == actor.pk


def fresh_world(transport):
    from django.db import connection
    assert connection.get_autocommit() and not connection.in_atomic_block, "D11 construction needs committed setup (613)"
    world = seeded_world()
    if transport == "browser":
        warm_browser(world.clients[transport], world.actor)
    return world


@pytest.fixture
def completion_world(completion_seed):
    from tests.census.adapters.serializer_factory_D06 import World
    base = completion_seed
    for row in base.objects.values():
        row.refresh_from_db()
    return World(base.space, base.actor, dict(base.objects), base.clients)


def construct(operation, contract, world, transport):
    """No fake transition/quantity UPDATE: services build the starting state."""
    from apps.boxes.models import QrCode
    from apps.machines.models import MachineType
    from apps.makerspaces import member_units
    from apps.operations import services
    from apps.operations.models import QrPrintBatch
    from apps.operations.models_stocktake_discipline import StocktakePolicy

    world = DomainWorlds(world).for_operation(operation)
    owner = contract.owner.rsplit(".", 1)[-1]
    objects, actor, space = world.objects, world.actor, world.space
    values, bindings = {}, {}
    token = uuid4().hex[:12]
    if contract.family == "machine_types":
        config = {"metering_unit": "minutes", "requires_booking": False}
        objects["machine_type"] = MachineType.objects.create(
            makerspace=space, slug="d11-" + token, name="Before " + token,
            is_builtin=False, capability_config=config)
        values = {"name": "After " + token, "capability_config": config}
        if contract.method == "POST":
            values["slug"] = "new-" + token
    elif contract.family == "units":
        unit = member_units.create_unit(actor, space, name="Before " + token, code="BEFORE")
        parent = member_units.create_unit(actor, space, name="Parent " + token, code="PARENT")
        objects.update(unit=unit, parent_unit=parent)
        if owner == "MemberUnitRestoreView":
            objects["unit"] = member_units.move_unit(actor, unit, parent.pk)
            objects["unit"] = member_units.archive_unit(actor, objects["unit"])
        values = {"MemberUnitListView": {"name": "New " + token, "code": "NEW"},
                  "MemberUnitDetailView": {"name": "After " + token},
                  "MemberUnitMoveView": {"parent_id": parent.pk},
                  "MemberUnitLevelsView": {"levels": ["Region", "Branch"]}}.get(owner, {})
    elif contract.family == "stocktakes":
        # A second real manager counts; the acting manager may review the result.
        # This retains the maker/checker rule instead of nulling started_by.
        from tests.accounts.account_factories import make_staff
        counter = make_staff(space, username="d11-counter-" + token)
        StocktakePolicy.objects.update_or_create(makerspace=space, defaults={"variance_threshold": 0})
        stocktake = services.create_stocktake(counter, space, {"notes": "D11 count", "blind": False})
        objects["stocktake"] = stocktake
        if owner not in {"StocktakeListCreateView", "StocktakeCountLineView"}:
            services.add_stocktake_line(counter, stocktake,
                {"product_id": objects["product"].pk, "counted_quantity": 8, "condition": "available"})
        if owner in {"StocktakeApproveView", "StocktakeApplyAdjustmentsView"}:
            objects["stocktake"] = services.complete_stocktake(counter, stocktake)
        if owner == "StocktakeApplyAdjustmentsView":
            objects["stocktake"] = services.approve_stocktake(actor, objects["stocktake"])
        values = {"StocktakeListCreateView": {"notes": "New count", "blind": False},
                  "StocktakeCountLineView": {"product_id": objects["product"].pk,
                                             "counted_quantity": 8, "condition": "available"}}.get(owner, {})
    elif contract.family == "qr_batches":
        objects["batch"] = QrPrintBatch.objects.create(makerspace=space, title="D11 labels", created_by=actor)
        qr = QrCode.objects.create(makerspace=space, target_type="product",
                                   target_id=objects["product"].pk, created_by=actor)
        objects["product_qr"] = qr
        values = ({"title": "New labels"} if owner == "QrPrintBatchListCreateView" else
                  {"qr_code_id": qr.pk, "label_text": "D11 caption", "sort_order": 3})
    elif contract.family == "assets":
        # Decision 1091: unit QR generation no longer flips a quantity item, so the world starts with an
        # individual item that has no units yet (the state the old flip produced before any unit existed).
        product = objects["product"]
        product.tracking_mode = "individual"
        product.total_quantity = product.available_quantity = product.reserved_quantity = product.issued_quantity = 0
        product.damaged_quantity = product.lost_quantity = product.needs_fix_quantity = 0
        product.save()
        if owner != "AssetGenerateView":
            generated, _batch = services.generate_assets_with_qr(actor, objects["product"], {"count": 1})
            objects["asset"] = generated[0]["asset"]
            objects["asset_qr"] = generated[0]["qr"]
            if owner == "AssetQrView":
                from apps.boxes.services import revoke_qr_code
                revoke_qr_code(actor, generated[0]["qr"])
        values = {"InventoryAssetDetailView": {"asset_tag": "After-" + token, "notes": "D11 edited"},
                  "InventoryAssetStatusActionView": {"action": "shelve"},
                  "AssetGenerateView": {"count": 2, "name_prefix": "D11 unit"}}.get(owner, {})
    elif contract.family == "quantity":
        values = {"delta_available": 2, "delta_damaged": 1, "delta_lost": 0, "reason": "D11 adjustment"}
    elif contract.family == "containers":
        values = {"label": "After-" + token, "location": "D11 shelf"}
    elif contract.family == "transfers":
        values = {"source_container_id": None, "destination_container_id": objects["box"].pk,
                  "reason": "D11 relocation", "lines": [{"product_id": objects["product"].pk, "quantity": 2}]}
    if "<int:pk>" in operation.path:
        bindings["pk"] = objects[contract.target].pk
    prepared = prepare_operation(operation, world, transport=transport, values=values, bindings=bindings)
    if prepared.serializer is not None:
        assert prepared.serializer.partial is False
        assert prepared.serializer.is_valid() is True
    return SimpleNamespace(world=world, prepared=prepared, contract=contract, operation=operation)


def refusal_state(case):
    """A real incompatible state for declared bodyless commands."""
    from apps.makerspaces import member_units
    from apps.operations import services
    world, contract = case.world, case.contract
    owner = contract.owner.rsplit(".", 1)[-1]
    if owner == "StocktakeCompleteView":
        services.complete_stocktake(world.actor, world.objects["stocktake"])
        return 409, "invalid_transition"
    if owner in {"StocktakeApproveView", "StocktakeApplyAdjustmentsView"}:
        if owner == "StocktakeApplyAdjustmentsView":
            services.apply_stocktake_adjustments(world.actor, world.objects["stocktake"])
        else:
            services.approve_stocktake(world.actor, world.objects["stocktake"])
        return 409, "invalid_transition"
    if owner == "MemberUnitArchiveView":
        member_units.create_unit(world.actor, world.space, name="Child", code="CHILD",
                                 parent_id=world.objects["unit"].pk)
        return 400, "member_unit_has_children"
    if owner == "MemberUnitRestoreView":
        member_units.archive_unit(world.actor, world.objects["parent_unit"])
        return 400, "member_unit_archived"
    if owner == "InventoryAssetRetireView":
        from tests.census.generated_proofs_census_D11 import committed_send
        from tests.modules.switch_matrix_object_helpers import response_pair
        assert response_pair(committed_send(case)) == (200, None)
        return 409, "asset_retired"
    if owner == "AssetQrView":
        # Valid local standing, missing MANAGE_QR: decision 593 requires 403.
        from tests.accounts.account_factories import make_staff
        from tests.census.inventory_census_D07 import clients_for
        from tests.accounts.mfa_helpers import enrolled
        from apps.accounts import mfa_policy
        from apps.accounts import rbac
        from apps.accounts.staff_identity import has_staff_role
        actor = make_staff(world.space, username="d11-no-qr-" + uuid4().hex[:12], role_slug="handover")
        factor, _ = enrolled(actor)
        mfa_policy.stamp(actor, factor)
        assert has_staff_role(actor, world.space.pk) is True
        assert rbac.can(actor, rbac.Action.MANAGE_QR, world.space.pk) is False
        clients = clients_for(actor, world.space)
        if case.transport == "browser":
            warm_browser(clients["browser"], actor)
        case.prepared.world.client = clients[case.transport]
        return 403, "permission_denied"
    raise AssertionError((contract, "Missing exact refusal constructor"))

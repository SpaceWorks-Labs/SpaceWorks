"""Actual foreign objects, selected by the production origin-scope model registry."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.db import transaction
from django.utils import timezone

from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.origin_scope_routes import MODEL_LOOKUPS
from tests.census.inventory_census_D07 import MISSING, PARAM, answer, clients_for, operations, send, staff
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy]

# These are fixture recipes, not an operation list. Every live alias and verb
# whose authoritative owner uses one of these models is enrolled automatically.
MODELS = frozenset({
    "inventory.InventoryProduct", "inventory.Category", "boxes.Box", "events.Event",
    "bookings.BookableSpace", "machines.MachineType", "machines.Machine",
    "makerspaces.MakerspaceMembership", "makerspaces.MakerspaceRole",
    "shop.ShopProduct", "shop.ShopVariant", "payments.Payment",
    "inventory.InventoryAsset", "boxes.QrCode", "evidence.EvidencePhoto",
    "hardware_requests.HardwareRequest", "bookings.Booking", "machines.MachineSession",
    "operations.StockTransfer", "operations.StocktakeSession", "operations.QrPrintBatch",
})


def object_operations():
    for op in operations():
        lookup = MODEL_LOOKUPS.get(op.bare_name)
        params = {name for _converter, name in PARAM.findall(op.path)}
        if staff(op) and lookup and lookup[0] in MODELS and params & {"pk", "product_pk"}:
            yield op


OBJECT_HTTP_CASES = {op.key for op in object_operations()}


def object_parameters():
    from tests.census.confirmed_census_D07 import defect_marks
    return [pytest.param(op, transport, id=transport + "-" + op.method + ":" + op.path,
            marks=defect_marks(transport + "-" + op.method + ":" + op.path, objects=True))
            for transport in ("browser", "native") for op in object_operations()]


def platform_only(op):
    # Platform-only admission is role-based and target-independent (oracles_census_D07):
    # a tenant space manager is refused for the home object too, by decision.
    from apps.accounts.delegated_routes import PLATFORM_ONLY, route_class
    return route_class(op.bare_name) == PLATFORM_ONLY


def create(model, **values):
    return apps.get_model(model).objects.create(**values)


@pytest.fixture(scope="module")
def object_world(django_db_setup, django_db_blocker):
    from tests.census.fixtures_census_D02 import seed_context
    with django_db_blocker.unblock(), seed_context():
        from apps.encryption.models import PiiGlobalWriteFence
        PiiGlobalWriteFence.objects.get_or_create(pk=1)
        home = live_space("d07-object-home", MODULE_KEYS)
        away = live_space("d07-object-away", MODULE_KEYS)
        actor = staff_account(home, "d07-object-manager", "space_manager")
        owner = staff_account(away, "d07-object-owner", "space_manager")
        clients = clients_for(actor, home)
        rows = {}
        for tenant in (home, away):
            person = actor if tenant == home else owner
            kind = create("machines.MachineType", makerspace=tenant, name="D07 type", slug="d07-type", is_builtin=False)
            product = create("shop.ShopProduct", makerspace=tenant, name="D07 shop", slug="d07-shop")
            start = timezone.now() + timedelta(days=1)
            rows[tenant.pk] = {
                "inventory.InventoryProduct": create("inventory.InventoryProduct", makerspace=tenant,
                    name="D07 hardware", tracking_mode="individual", total_quantity=1, available_quantity=1),
                "inventory.Category": create("inventory.Category", makerspace=tenant, name="D07 category", slug="d07-category"),
                "boxes.Box": create("boxes.Box", makerspace=tenant, label="D07 shelf"),
                "events.Event": create("events.Event", makerspace=tenant, title="D07 event", starts_at=start,
                    ends_at=start + timedelta(hours=1), status="published", is_public=True),
                "bookings.BookableSpace": create("bookings.BookableSpace", makerspace=tenant, name="D07 room"),
                "machines.MachineType": kind,
                "machines.Machine": create("machines.Machine", makerspace=tenant, machine_type=kind, name="D07 machine"),
                "makerspaces.MakerspaceMembership": MakerspaceMembership.staff_tracks.get(
                    makerspace=tenant, user=actor if tenant == home else owner),
                "makerspaces.MakerspaceRole": tenant.roles.get(slug="space_manager"),
                "shop.ShopProduct": product,
                "shop.ShopVariant": create("shop.ShopVariant", makerspace=tenant, product=product, name="D07 variant", price=0),
                "payments.Payment": create("payments.Payment", makerspace=tenant, member=actor if tenant == home else owner,
                    created_by=actor if tenant == home else owner,
                    subject_type="makerspace_membership", subject_id=MakerspaceMembership.staff_tracks.get(
                        makerspace=tenant, user=person).pk, amount="1.00", currency="usd", provider="unclaimed"),
            }
            objects = rows[tenant.pk]
            objects.update({
                "inventory.InventoryAsset": create("inventory.InventoryAsset", makerspace=tenant,
                    product=objects["inventory.InventoryProduct"], asset_tag="D07 asset"),
                "boxes.QrCode": create("boxes.QrCode", makerspace=tenant, target_type="box",
                    target_id=objects["boxes.Box"].pk, created_by=person),
                "evidence.EvidencePhoto": create("evidence.EvidencePhoto", makerspace=tenant,
                    evidence_type="issue", object_key=f"evidence/{tenant.pk}/issue/d07", uploaded_by=person),
                "hardware_requests.HardwareRequest": create("hardware_requests.HardwareRequest",
                    makerspace=tenant, requester=person, requester_username=person.username),
                "bookings.Booking": create("bookings.Booking", space=objects["bookings.BookableSpace"],
                    member=person, name=person.display_name, email=person.email,
                    starts_at=start, ends_at=start + timedelta(hours=1)),
                "machines.MachineSession": create("machines.MachineSession", makerspace=tenant,
                    machine=objects["machines.Machine"], machine_type=kind, member=person,
                    source="staff", started_at=timezone.now()),
                "operations.StockTransfer": create("operations.StockTransfer", makerspace=tenant,
                    source_makerspace=tenant, destination_makerspace=tenant, reason="D07", created_by=person),
                "operations.StocktakeSession": create("operations.StocktakeSession", makerspace=tenant,
                    started_by=person),
                "operations.QrPrintBatch": create("operations.QrPrintBatch", makerspace=tenant,
                    title="D07 labels", created_by=person),
            })
        yield SimpleNamespace(home=home, away=away, actor=actor, clients=clients, rows=rows)
        transaction.set_rollback(True)


def _body(**values):
    """Replace the generated body with one the HOME objects admit."""
    def finish(prepared):
        prepared.body.clear()
        prepared.body.update(values)
    return finish


def home_state(op, world, local):
    """The state the HOME object must be in before its own request is admitted (rolled back with the test)."""
    from tests.census.adapters.d07_generated_state import State, _no_show

    name = op.bare_name
    if name == "events-programme-admin-shift-signup-no-show":
        return _no_show(local)
    rows = world.rows[world.home.pk]
    if name == "admin-event-badge-desk" and op.method == "POST":
        person = rows["makerspaces.MakerspaceMembership"].user
        entry = create("events.EventRegistration", event=rows["events.Event"], member=person, name="D07 guest",
                       email=person.email or "d07-guest@example.test", status="registered")
        return State(finish=_body(checkin_token=str(entry.checkin_token)))
    if name == "qr-print-batch-items-bulk":
        return State(finish=_body(product_ids=[rows["inventory.InventoryProduct"].pk]))
    if name == "request-declare-lost":
        product = create("inventory.InventoryProduct", makerspace=world.home, name="D07 lent", tracking_mode="quantity",
                         total_quantity=1, available_quantity=0, issued_quantity=1)
        loan = rows["hardware_requests.HardwareRequest"]
        create("hardware_requests.HardwareRequestItem", request=loan, product=product, requested_quantity=1,
               accepted_quantity=1, issued_quantity=1)
        type(loan).objects.filter(pk=loan.pk).update(status="issued", issue_evidence=rows["evidence.EvidencePhoto"])
        return State(finish=_body(reason="other", remark="D07 lost"))
    if name == "admin-bookable-space-reactivate":
        type(rows["bookings.BookableSpace"]).objects.filter(pk=rows["bookings.BookableSpace"].pk).update(is_active=False)
    elif name == "admin-machine-consumption-log":
        type(rows["inventory.InventoryProduct"]).objects.filter(pk=rows["inventory.InventoryProduct"].pk).update(
            tracking_mode="quantity")
    elif name == "stocktake-count-line-delete":
        local.objects["operations.StocktakeLine"] = create(
            "operations.StocktakeLine", stocktake=rows["operations.StocktakeSession"],
            product=rows["inventory.InventoryProduct"])
    return State()


def snapshot(world):
    return ({(tenant, model): row.__class__._base_manager.filter(pk=row.pk).values().get()
             for tenant, models in world.rows.items() for model, row in models.items()}, domain_audit_count())


@pytest.mark.parametrize("op,transport", object_parameters())
def test_foreign_object_and_missing_id_have_identical_404_without_writes(op, transport, object_world):
    from django.urls import resolve
    from tests.census.adapters.d07_factory import from_objects, prepare
    from tests.census.oracles_census_D07 import early_answer

    model, _owner_field = MODEL_LOOKUPS[op.bare_name]
    prepared, bindings = None, {}
    if early_answer(op) is None:
        local = from_objects(object_world.home, object_world.actor,
                             object_world.rows[object_world.home.pk], object_world.clients)
        state = home_state(op, object_world, local)
        prepared = prepare(op, local, transport=transport, bindings=state.bindings or None)
        if state.finish:
            state.finish(prepared)
        path = prepared.path if hasattr(prepared, "path") else prepared.url
        bindings = resolve(path).kwargs
    selector = "pk" if any(name == "pk" for _conv, name in PARAM.findall(op.path)) else "product_pk"
    from tests.census.oracles_census_D07 import native_session_only
    if prepared is not None and not platform_only(op) and native_session_only(op, transport) is None:
        # Review R1 finding 3: the identical HOME request must be admitted before
        # the foreign/missing equality may count (rolled back; no world change).
        from tests.census.assertions_census_D07 import home_control
        home_control(object_world.clients[transport], op, transport, tenant=object_world.home.pk,
                     body=prepared.body, bindings=bindings)
    before = snapshot(object_world)
    responses = []
    for target in (object_world.rows[object_world.away.pk][model].pk, MISSING):
        with no_domain_writes(route_name=op.bare_name):
            response = send(object_world.clients[transport], op, tenant=object_world.home.pk,
                            body=prepared.body if prepared else None,
                            bindings={**bindings, selector: target})
        assert snapshot(object_world) == before
        responses.append(response)
    from tests.census.oracles_census_D07 import foreign_answer
    from tests.census.assertions_census_D07 import canonical_auth_refusal, identical_native_refusals
    for response in responses:
        with canonical_auth_refusal(response):
            assert answer(response) == foreign_answer(op, transport), (op.key, transport, response.data)
    with identical_native_refusals(responses, transport):
        assert responses[0].data == responses[1].data


def test_every_fixture_recipe_is_real_and_every_selected_method_is_enrolled(object_world):
    from tests.census.confirmed_census_D07 import results
    live = {transport + "-" + op.method + ":" + op.path
            for op in object_operations() for transport in ("browser", "native")}
    for key in ("browser_object_403", "native_object_details"):
        assert set(results()[key]) <= live, "Stale r2 object defect provenance"
    assert set(object_world.rows[object_world.home.pk]) == MODELS
    assert set(object_world.rows[object_world.away.pk]) == MODELS
    assert OBJECT_HTTP_CASES == {op.key for op in object_operations()}
    assert OBJECT_HTTP_CASES
    for op in object_operations():
        model, owner_field = MODEL_LOOKUPS[op.bare_name]
        row = object_world.rows[object_world.away.pk][model]
        assert row.__class__._base_manager.filter(pk=MISSING).exists() is False
        assert row.__class__._base_manager.filter(pk=row.pk).values_list(owner_field, flat=True).get() == object_world.away.pk

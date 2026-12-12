"""Tenant-local rows for the D07 inventory, discovery and page controls."""
from uuid import uuid4


TRANSFER = ("stock-transfers", "POST")
APPROVE = ("stocktake-approve", "POST")
APPLY = ("stocktake-apply-adjustments", "POST")
COUNT = ("stocktake-count-lines", "POST")
SCAN = ("stocktake-resolve-scan", "POST")
SCHEDULE = ("stocktake-schedules", "GET")
INVENTORY = {TRANSFER, APPROVE, APPLY, COUNT, SCAN, SCHEDULE}
BOOKINGS = ("admin-accessible-booking-spaces", "GET")
EVENTS = ("admin-accessible-events", "GET")
HOSTS = ("admin-event-host-options", "GET")
ATTENDANCE = ("admin-organized-event-attendance", "GET")
QUEUE = ("admin-event-registration-queue", "GET")
PICKERS = {BOOKINGS, EVENTS, HOSTS, ATTENDANCE}
ORIGINS = ("website-origins", "GET")
ORIGIN = "https://d07-embed.example.com"
UPLOAD = ("makerspace-public-page-assets", "POST")
READ = ("makerspace-public-page-asset", "GET")
DELETE = ("makerspace-public-page-asset", "DELETE")
ASSETS = {UPLOAD, READ, DELETE}
CASES = INVENTORY | PICKERS | ASSETS | {QUEUE, ORIGINS}


def inventory_control(case, world):
    from django.utils import timezone
    from apps.boxes.models import QrCode
    from apps.inventory.models import InventoryProduct
    from apps.operations import services
    from apps.operations.models_stocktake_discipline import StocktakePolicy, StocktakeSchedule
    from tests.accounts.account_factories import make_staff

    space, actor = world.space, world.actor
    tenant = {"makerspace_id": space.pk}
    box = world.objects["boxes.Box"]
    if case == SCHEDULE:
        # 1290 sweep: supply a live schedule for the paginated discipline list; backend/apps/operations/views_stocktake_discipline.py:104-113
        row = StocktakeSchedule.objects.create(makerspace=space, container=box, name="D07 weekly count",
                                               interval_days=7, next_due=timezone.localdate())
        return tenant, None, None, row
    product = InventoryProduct.objects.create(makerspace=space, name="D07 counting stock", tracking_mode="quantity",
                                              total_quantity=10, available_quantity=10)
    if case == TRANSFER:
        # 1290 sweep: relocate a whole local quantity row using its exact product and destination IDs; backend/apps/operations/services_transfers.py:112-150
        return tenant, {"destination_container_id": box.pk, "reason": "D07 relocation",
                        "lines": [{"product_id": product.pk, "quantity": 10}]}, None, (product, box)

    # 1290 sweep: exercise the variance approval branch with a distinct counter and live quantity; backend/apps/operations/services_stocktake_workflow.py:142-199
    StocktakePolicy.objects.update_or_create(makerspace=space, defaults={"variance_threshold": 0})
    counter = make_staff(space, username=f"d07-counter-{uuid4().hex[:8]}") if case in {APPROVE, APPLY} else actor
    session = services.create_stocktake(counter, space, {"notes": "D07 stocktake", "blind": False})
    binding = {"pk": session.pk}
    line = {"product_id": product.pk, "counted_quantity": 8, "condition": "available"}
    if case == COUNT:
        return binding, line, None, product
    if case == SCAN:
        qr = QrCode.objects.create(makerspace=space, created_by=actor, target_type="product", target_id=product.pk)
        return binding, {"payload": qr.payload}, None, product
    services.add_stocktake_line(counter, session, line)
    session = services.complete_stocktake(counter, session)
    assert (session.variance_threshold, session.approval_required, session.status) == (0, True, "completed")
    if case == APPLY:
        session = services.approve_stocktake(actor, session)
        assert (session.status, session.approved_by_id) == ("approved", actor.pk)
    return binding, {}, None, session


def discovery_control(case, world):
    from apps.events import services
    from tests.census.adapters.d07_sweep_batch04_bookings import new_room
    from tests.census.adapters.d07_sweep_batch06_events import member, new_event

    # 1290 sweep: include the native query selector for accessible lists and seed their authorized projection; backend/apps/makerspaces/origin_scope.py:151-156 and backend/apps/bookings/views_accessible_spaces.py:24-35
    scope = {"makerspace_id": world.space.pk}
    if case == BOOKINGS:
        return {}, None, scope, new_room(world)
    if case == HOSTS:
        return {}, None, None, world.space
    if case == EVENTS:
        return {}, None, scope, new_event(world)
    if case == QUEUE:
        # 1290 sweep: a pending registration reaches the per-event PII admission check; backend/apps/events/views_registration_queue.py:66-89
        event = new_event(world, publish=True, approval=True)
        row = services.register(event, member=member(world, "queue"), actor=world.actor, staff_registration=True)
        assert row.status == "pending_approval"
        return scope, None, {"event": event.pk, "status": row.status}, row
    # 1290 sweep: use real organizer authority and a counted registration; backend/apps/events/views_admin_organized_attendance.py:57-77
    from apps.events.models import EventOrganizer
    from tests.events.test_event_organizers import grant, link, make_org

    event = new_event(world, publish=True)
    organization = make_org("d07-organized-attendance")
    link(organization, world.space)
    grant(organization, world.actor, ["manage_events"])
    EventOrganizer.objects.create(event=event, organization=organization)
    row = services.register(event, member=member(world, "attendance"), actor=world.actor, staff_registration=True)
    assert row.status == "registered"
    return {}, None, None, event


def asset_control(case, world):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from apps.makerspaces.public_page_assets import upload
    from apps.makerspaces.public_page_services import read_editor
    from tests.census.adapters.d07_state_builders import png_bytes

    # 1290 sweep: build from the live page version and use the durable upload writer before read or delete; backend/apps/makerspaces/public_page_assets.py:38-93
    pk = world.space.pk
    bindings = {"pk": pk}
    version = read_editor("makerspace", pk, actor=world.actor)["version"]
    body = {"file": SimpleUploadedFile("d07-page.png", png_bytes(), content_type="image/png"),
            "version": version, "alt_text": "D07 workbench"}
    if case == UPLOAD:
        return bindings, body, None, version
    result = upload("makerspace", pk, actor=world.actor, **body)
    return {**bindings, "asset_id": result["asset"]["id"]}, (
        {"version": result["state"]["version"]} if case == DELETE else None), None, result


def control(case, world):
    if case in INVENTORY:
        return inventory_control(case, world)
    if case in ASSETS:
        return asset_control(case, world)
    if case == ORIGINS:
        # 1290 sweep: expose the valid stored allow-list as the declared nonempty field; backend/apps/makerspaces/website_settings_views.py:32-50
        from apps.makerspaces.website_origins import validate_origins

        world.space.website_embed_origins = validate_origins([ORIGIN])
        world.space.save(update_fields=["website_embed_origins"])
        return {"makerspace_id": world.space.pk}, None, None, [ORIGIN]
    return discovery_control(case, world)


def filtered_rows(case, actions):
    # 1290 sweep: assert complete empty projections for standing staff outside the picker scope; backend/apps/bookings/booking_authority.py:90-105 and backend/apps/events/views_admin_organized_attendance.py:57-77
    action = {BOOKINGS: "manage_bookings", EVENTS: "manage_events", HOSTS: "manage_events"}.get(case)
    if action is not None and action not in actions:
        return [] if case == HOSTS else {"count": 0, "next": None, "previous": None, "results": []}
    if case == ATTENDANCE:
        return {"results": [], "totals": {"events": 0, "registered": 0, "attended": 0}, "truncated": False}
    return None


def assert_control(case, response, witness, store):
    # 1290 sweep: tie the schema witnesses to the seeded IDs, lifecycle or private bytes; backend/apps/operations/views_stocktake.py:90-150 and backend/apps/makerspaces/public_page_asset_views.py:38-66
    if case == READ:
        from apps.makerspaces.models_public_pages import MakerspacePublicPageAsset

        key = MakerspacePublicPageAsset.objects.get(pk=witness["asset"]["id"]).object_key
        assert response.content == store[key]
        assert (response["Content-Type"], response["Cache-Control"]) == ("image/webp", "private, no-store")
        return
    data = response.data
    if case == TRANSFER:
        product, box = witness
        assert (data["source_makerspace"], data["destination_makerspace"], data["destination_container"]) == (
            product.makerspace_id, product.makerspace_id, box.pk)
        assert [(row["product"], row["quantity"]) for row in data["lines"]] == [(product.pk, 10)]
    elif case in {APPROVE, APPLY}:
        assert (data["id"], data["status"], data["approval_required"]) == (
            witness.pk, "approved" if case == APPROVE else "applied", True)
    elif case == COUNT:
        assert (data["product"], data["counted_quantity"], data["variance_quantity"]) == (witness.pk, 8, -2)
    elif case == SCAN:
        assert data == {"type": "product", "product_id": witness.pk, "name": witness.name}
    elif case == HOSTS:
        assert witness.pk in {row["id"] for row in data}
    elif case in {BOOKINGS, EVENTS, SCHEDULE}:
        assert witness.pk in {row["id"] for row in data["results"]}
    elif case == QUEUE:
        assert data["count"] == 1
        assert [(row["id"], row["status"], row["event"]["id"]) for row in data["results"]] == [
            (witness.pk, "pending_approval", witness.event_id)]
    elif case == ATTENDANCE:
        assert [(row["event_id"], row["registered"], row["attended"]) for row in data["results"]] == [
            (witness.pk, 1, 0)]
        assert data["totals"] == {"events": 1, "registered": 1, "attended": 0}
    elif case == ORIGINS:
        assert data == {"origins": witness}
    elif case == UPLOAD:
        asset = data["asset"]
        assert asset["alt_text"] == "D07 workbench" and asset["id"] > 0
        assert data["state"]["version"] == witness + 2 and asset in data["state"]["assets"]
    elif case == DELETE:
        assert data["version"] == witness["state"]["version"] + 1
        assert witness["asset"]["id"] not in {row["id"] for row in data["assets"]}

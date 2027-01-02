"""Counted inventory, linked machine bookings and damaged loan fixtures."""
from datetime import timedelta
from uuid import uuid4


ADJUST = "admin-inventory-adjust-quantity"
IMAGE = "admin-inventory-image"
REPAIRS = "admin-loan-repairs"
ACCESS = "admin-machine-access"
BOOKINGS = "admin-machine-bookings"
CANDIDATES = "admin-machine-consumable-candidates"
CONSUMABLES = "admin-machine-consumables"
MACHINE = "admin-machine-detail"
DOCUMENT = ("admin-machine-document-detail", "DELETE")
IMAGES = {(IMAGE, method) for method in ("POST", "PUT")}
LOANS = {(REPAIRS, method) for method in ("GET", "POST")}
CASES = IMAGES | LOANS | {DOCUMENT, (ADJUST, "POST"), (ACCESS, "POST"), (BOOKINGS, "GET"),
                         (CANDIDATES, "GET"), (CONSUMABLES, "GET"), (CONSUMABLES, "POST"), (MACHINE, "PATCH")}


def quantity_product(world):
    from apps.inventory.models import InventoryProduct, TrackingMode

    return InventoryProduct.objects.create(makerspace=world.space, name="D07 counted stock",
        tracking_mode=TrackingMode.QUANTITY, total_quantity=5, available_quantity=5)


def local_machine(world):
    from apps.machines.models import Machine
    from tests.census.adapters.d07_models import local_row

    return local_row(Machine, world)


def machine_booking(world, starts_at, ends_at):
    # 1290 sweep: book the time of a real machine in the existing type scope, with an admitted local booker; backend/apps/bookings/services_bookings.py:84-139 and backend/apps/events/machine_link_access.py:25-45
    from apps.bookings.models import BookableSpace
    from apps.bookings.services_bookings import create_booking
    from apps.machines.models import Machine
    from tests.census.adapters.d07_sweep_batch06_events import member

    source = local_machine(world)
    machine = Machine.objects.create(makerspace=world.space, machine_type=source.machine_type,
                                     name="D07 workshop machine", open_to_all_members=True)
    bookable = BookableSpace.objects.create(makerspace=world.space, name="D07 workshop machine time",
        kind=BookableSpace.Kind.MACHINE, machine=machine, machine_type=machine.machine_type,
        approval_mode=BookableSpace.ApprovalMode.INSTANT)
    booker = member(world, "machine-booker")
    return create_booking(bookable, starts_at=starts_at, ends_at=ends_at, member=booker, actor=booker)


def damaged_loan(world, method, objects):
    # 1290 sweep: record the damaged return with evidence and bind that exact accountability line; backend/apps/hardware_requests/return_workflow.py:34-78 and backend/apps/maintenance/repairs/views_loan_handoff.py:81-111
    from apps.hardware_requests import workflow
    from apps.hardware_requests.models import RequesterAccountability
    from tests.census.adapters.d07_sweep_batch02_rows import return_command

    _, facts = return_command(world, objects)
    loan = world.objects["d07_return_loan"]
    photo = world.objects["d07_return_photo"]
    item = loan.items.get()
    workflow.return_items(world.actor, loan, photo.pk, "Cracked tip", facts["box_code"],
                          [{"item_id": item.pk, "returned": 0, "damaged": 1, "missing": 0}])
    line = RequesterAccountability.objects.get(request=loan, evidence_photo=photo)
    body = {"accountability_id": line.pk, "note": "Inspect the cracked tip"} if method == "POST" else None
    return {"request_id": loan.pk}, body, line


def machine_document(world, machine):
    # 1290 sweep: give delete a real reserved, promoted and charged PDF in the local SDK; backend/apps/admin_api/views_machine_documents.py:70-85,131-137 and backend/apps/machines/services.py:234-294
    from apps.machines import services, storage
    from tests.census.adapters.d07_subject_builders_r14c import MACHINE_PDF

    key = storage.machine_object_key(world.space.pk, storage.ext_for("application/pdf", "d07.pdf"))
    storage.presigned_upload(key, "application/pdf", exact_bytes=len(MACHINE_PDF))
    return services.attach_document(machine, world.actor, key, "manual", "d07.pdf")


def command(op, world, objects):
    from django.utils import timezone
    from apps.machines.services_consumables import link_consumable
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_state_builders import png_bytes
    from tests.census.adapters.d07_sweep_batch06_events import member
    from tests.census.adapters.d07_sweep_batch06_media import stage_cover

    name, method = case = op.bare_name, op.method
    with boundary_tenant_write(world.space.pk):
        if case in LOANS:
            return damaged_loan(world, method, objects)
        if name in {ADJUST, IMAGE}:
            # 1290 sweep: bind quantity stock and stage only supported, tenant-owned image bytes; backend/apps/admin_api/views_inventory_products.py:160-190 and views_inventory_images.py:55-125
            product = quantity_product(world)
            if name == ADJUST:
                body = {"delta_available": 2, "reason": "D07 counted stock correction"}
            elif method == "PUT":
                body = stage_cover(product, "items", objects)
            else:
                body = {"content_type": "image/png", "filename": "d07.png", "size": len(png_bytes())}
            return {"pk": product.pk}, body, product
        if name == BOOKINGS:
            start = (timezone.now() + timedelta(days=3)).replace(minute=0, second=0, microsecond=0)
            return {}, None, machine_booking(world, start, start + timedelta(hours=1))
        machine = local_machine(world)
        if name == ACCESS:
            # 1290 sweep: grant one actual active member access to the selected machine; backend/apps/admin_api/views_machine_access.py:156-184
            person = member(world, "machine-access")
            return {}, {"machine_id": machine.pk, "member_ids": [person.pk]}, (machine, person)
        if case == DOCUMENT:
            row = machine_document(world, machine)
            return {"pk": row.pk}, None, row
        if name == MACHINE:
            # 1290 sweep: change details through the actual PATCH serializer without its create-only type; backend/apps/admin_api/views_machines.py:207-228
            return {"pk": machine.pk}, {"name": f"D07 machine {uuid4().hex[:8]}"}, machine

        # 1290 sweep: provide an eligible counted product or its real machine link; backend/apps/admin_api/views_machine_consumables.py:47-73,143-150 and backend/apps/machines/services_consumables.py:53-90
        product = quantity_product(world)
        bindings = {"pk": machine.pk}
        if name == CANDIDATES:
            return bindings, None, product
        if method == "GET":
            link = link_consumable(machine, world.actor, measurement="count", product=product)
            return bindings, None, link
        return bindings, {"measurement": "count", "product_id": product.pk}, product


def assert_control(op, prepared, response, witness, actor):
    # 1290 sweep: prove the admitted command's actual stock, evidence, linked resource or upload; backend/apps/admin_api/views_inventory_images.py:65-76,131-149 and backend/apps/maintenance/repairs/views_loan_handoff.py:81-111
    name, method = case = op.bare_name, op.method
    if case == DOCUMENT:
        return
    data = response.data
    if name == ADJUST:
        assert (data["id"], data["total_quantity"], data["available_quantity"]) == (
            witness.pk, witness.total_quantity + 2, witness.available_quantity + 2)
    elif case == (IMAGE, "POST"):
        from tests.census.adapters.d07_sweep_batch06_media import staging_locator

        key = data["object_key"]
        assert key.startswith(f"items/{witness.makerspace_id}/") and key.endswith(".png")
        _, staged = staging_locator(key)
        assert data.get("fields", {}).get("key") == staged or data["url"].endswith("/" + staged)
    elif case == (IMAGE, "PUT"):
        from apps.inventory.public_image_storage import public_url

        assert (data["id"], data["image_url"]) == (witness.pk, public_url(prepared.body["object_key"]))
    elif name == REPAIRS:
        if method == "GET":
            assert data["request_id"] == witness.request_id
            line, = data["lines"]
        else:
            from apps.maintenance.repairs.loan_handoff import is_manager

            line = data["line"]
            assert data["created"] is True and data["issue_id"] > 0
            if is_manager(actor, witness.makerspace):
                assert (line["issue"]["id"], line["issue"]["state"]) == (data["issue_id"], "triaged")
            else:
                assert line["issue"] is None
        assert (line["accountability_id"], line["evidence_id"], line["handed_off"]) == (
            witness.pk, witness.evidence_photo_id, method == "POST")
    elif name == ACCESS:
        machine, person = witness
        assert data["failed"] == []
        assert [(row["machine"], row["member"], row["status"]) for row in data["granted"]] == [
            (machine.pk, person.pk, "live")]
    elif name == BOOKINGS:
        assert (witness.pk, witness.space.machine_id) in {
            (row["id"], row["machine_id"]) for row in data["results"]}
    elif name in {CANDIDATES, CONSUMABLES} and method == "GET":
        assert witness.pk in {row["id"] for row in data}
    elif name == CONSUMABLES:
        assert (data["product"], data["measurement"], data["available"]) == (
            witness.pk, "count", witness.available_quantity)
    else:
        assert (data["id"], data["name"], data["machine_type"]["id"]) == (
            witness.pk, prepared.body["name"], witness.machine_type_id)

"""Lane B (maintenance, hardware_requests, bookings) subject builders for the D07 role census (decision 1066).

Same pattern as `d07_subject_builders_r13`: a builder `fn(operation, world) -> path bindings` chained into
`d07_state_builders.BUILDERS`, the subject made by the writer production uses (never by setting a state field) and cached
in `world.objects` under a `d07b_` key, plus `route_facts` for body facts the sampler cannot derive (chained into
`d07_route_inputs_r13.route_inputs`). The census subject is always an INVENTORY ITEM (repairs, schedules, work orders) or a
ROOM (service state), so the area manager the contract names is `edit_inventory` / `manage_bookings`; an incident is
filed in the `other` area, which only the Space Manager reads (`maintenance/incidents/scope.py`).
"""
from datetime import date, timedelta

PRODUCT = "inventory_product"
ISSUE_STAGE = {  # url name -> stage the control needs (services_issues / services_work `_expect`)
    "admin-issue-detail": "triaged", "admin-issue-reject": "triaged", "admin-issue-fix": "triaged",
    "admin-issue-triage": "reported", "admin-issue-unassign": "assigned", "admin-issue-assign": "triaged",
    "admin-issue-dispatch": "triaged", "admin-issue-start": "triaged", "admin-issue-work-log": "triaged",
    "admin-issue-parts": "triaged", "admin-issue-quote": "triaged", "admin-issue-approve": "quote_pending",
    "admin-issue-payout": "quote_approved", "admin-issue-close": "fixed"}


def _unsupported(operation, what, exc):
    from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
    return UnsupportedAdapter(f"{operation.key}: {what}: {type(exc).__name__}: {exc}")


def _product(world):
    from apps.inventory.models import InventoryProduct
    from tests.census.adapters.d07_models import local_row
    return local_row(InventoryProduct, world)


def _contact(operation, world):
    """An external technician with an email address (the email channel needs no opt-in), by `create_contact`."""
    row = world.objects.get("d07b_contact")
    if row is None:
        from apps.maintenance.repairs import services_contacts
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        try:
            with boundary_tenant_write(world.space.pk):
                row = services_contacts.create_contact(world.actor, world.space,
                                                       {"name": "D07 technician", "email": "d07-tech@example.com"})
        except Exception as exc:
            raise _unsupported(operation, "technician could not be created", exc) from exc
        world.objects["d07b_contact"] = row
    return row


def issue_stage(operation, world):
    """An IssueReport of the inventory item walked to the stage the control needs by the repair writers.

    `reported` is a member's filing (`file_report`, source loan); every later stage starts from `open_issue` (a staff job is
    TRIAGED) and uses `assign` / `quote` / `decide_quote` / `fix`. One issue per stage is kept in the world."""
    stage = ISSUE_STAGE.get(operation.bare_name)
    if stage is None:
        return {}
    key = "d07b_issue:" + stage
    row = world.objects.get(key)
    if row is None:
        from decimal import Decimal
        from apps.maintenance.repairs import services_issues as issues, services_work as work
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        product = _product(world)
        try:
            with boundary_tenant_write(world.space.pk):
                if stage == "reported":
                    from apps.hardware_requests.models import HardwareRequest
                    from tests.census.adapters.d07_models import local_row
                    row = issues.file_report(
                        world.space, reporter=world.actor, source="loan", origin=local_row(HardwareRequest, world),
                        subject_type=PRODUCT, subject=product, title="D07 reported", description="census", validated=[])
                else:
                    row = issues.open_issue(world.actor, world.space, subject_type=PRODUCT, subject=product,
                                            title="D07 census repair")
                if stage == "assigned":
                    row = issues.assign(world.actor, row, myself=True)
                if stage in {"quote_pending", "quote_approved"}:
                    row = work.quote(world.actor, row, amount=Decimal("10.00"), currency="usd")
                if stage == "quote_approved":
                    row = work.decide_quote(world.actor, row, approve=True)
                if stage == "fixed":
                    row = issues.fix(world.actor, row, resolution="Fixed for the census")
        except Exception as exc:  # a switch that is off or an authority gap stays a NAMED gap with its cause
            raise _unsupported(operation, f"repair issue could not reach {stage}", exc) from exc
        world.objects[key] = row
    return {"pk": row.pk}


def work_order(operation, world):
    """An open work order for the inventory item, made by `create_work_order` (the writer the issue and the list route use)."""
    if operation.bare_name not in {"admin-work-order-status", "admin-work-order-assign"}:
        return {}
    row = world.objects.get("d07b_work_order")
    if row is None:
        from apps.maintenance import work_orders
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        try:
            with boundary_tenant_write(world.space.pk):
                row = work_orders.create_work_order(world.actor, world.space, subject_type=PRODUCT,
                                                    subject=_product(world), title="D07 census order")
        except Exception as exc:
            raise _unsupported(operation, "work order could not be created", exc) from exc
        world.objects["d07b_work_order"] = row
    return {"pk": row.pk}


def subject_schedule(operation, world):
    """An item maintenance schedule made by `create_schedule`."""
    witness = operation.bare_name == "admin-subject-maintenance" and operation.method == "GET"  # the list needs a visible row
    if not witness and operation.bare_name not in {"admin-subject-maintenance-detail", "admin-subject-maintenance-run"}:
        return {}
    row = world.objects.get("d07b_schedule")
    if row is None:
        from apps.maintenance.repairs import maintenance_subjects
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        try:
            with boundary_tenant_write(world.space.pk):
                row = maintenance_subjects.create_schedule(
                    world.actor, world.space, subject_type=PRODUCT, subject=_product(world),
                    description="D07 census", interval_days=30, next_due=date.today() + timedelta(days=30))
        except Exception as exc:
            raise _unsupported(operation, "item schedule could not be created", exc) from exc
        world.objects["d07b_schedule"] = row
    return {} if witness else {"pk": row.pk}


INCIDENT_ROUTES = {"admin-incident-detail", "admin-incident-actions", "admin-incident-assignees"}


def incident(operation, world):
    """An incident filed in the `other` area (the Space Manager's alone) by the trusted writer, plus one follow-up action."""
    name = operation.bare_name
    if name not in INCIDENT_ROUTES | {"admin-incident-action-detail"}:
        return {}
    key = "d07b_incident"
    row = world.objects.get(key)
    if row is None:
        from apps.maintenance.incidents import services
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        try:
            with boundary_tenant_write(world.space.pk):
                row = services.record_incident(world.space, title="D07 census incident", actor=world.actor, area="other")
                world.objects["d07b_incident_action"] = services.add_action(world.actor, row, description="D07 follow-up")
        except Exception as exc:
            raise _unsupported(operation, "incident could not be filed", exc) from exc
        if row is None:
            from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
            raise UnsupportedAdapter(f"{operation.key}: safety.incidents is off in the census world")
        world.objects[key] = row
    return {"pk": world.objects["d07b_incident_action"].pk if name == "admin-incident-action-detail" else row.pk}


def failed_replay(operation, world):
    """A retained FAILED kiosk replay (the shape the recovery suite builds, `test_defects_593_d07._failed_replay`)."""
    if operation.bare_name not in {"admin-kiosk-replay-detail", "admin-kiosk-replay-resolve"}:
        return {}
    row = world.objects.get("d07b_replay")
    if row is None:
        from uuid import uuid4
        from django.utils import timezone
        from apps.hardware_requests.models import ReplayCommand
        from apps.makerspaces.kiosk_station_services import create_station
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        now = timezone.now()
        try:
            with boundary_tenant_write(world.space.pk):
                station, _credential, _pin = create_station(world.space, actor=world.actor, name="D07 replay", kind="scanner")
                row = ReplayCommand.objects.create(
                    makerspace=world.space, station=station, actor=world.actor, operator_lease_id=uuid4(),
                    station_session_id=uuid4(), station_version=1, client_command_id=uuid4(), aggregate_id=uuid4(),
                    payload_fingerprint="f" * 64, operation_kind="assign_box", operation_version=1, sequence=1,
                    client_created_at=now, expires_at=now + timedelta(minutes=10), state="failed", completed_at=now,
                    failure_code="box_mismatch", failure_detail="Retained")
        except Exception as exc:
            raise _unsupported(operation, "failed replay could not be built", exc) from exc
        world.objects["d07b_replay"] = row
    return {"pk": row.pk}


def replay_list(operation, world):
    """The failed-replay LIST is empty without one retained failure (a list control needs its result witness)."""
    if operation.bare_name != "admin-kiosk-replay-list":
        return {}
    failed_replay(type(operation)(operation.path, "admin-kiosk-replay-detail", operation.method, operation.callback), world)
    return {}


def booking_context_request(operation, world):
    """The HardwareRequest the booking-context routes hang off: a reviewed (non-loan) request in the home space."""
    if operation.bare_name not in {"admin-request-booking-context"}:
        return {}
    from apps.hardware_requests.models import HardwareRequest
    from tests.census.adapters.d07_models import local_row
    return {"request_id": local_row(HardwareRequest, world).pk}


def direct_loan_context(operation, world):
    """The admin direct loan the `direct-loans/<loan_id>/booking-context` route hangs off (provenance `admin_direct`; the
    `request` it carries is the context's request, `loan_context_access.request_for_path`)."""
    if operation.bare_name != "admin-direct-loan-booking-context":
        return {}
    row = world.objects.get("d07b_direct_loan")
    if row is None:
        from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        from tests.census.adapters.d07_models import local_row
        try:
            request = local_row(HardwareRequest, world)
            with boundary_tenant_write(world.space.pk):
                row = PublicToolLoan.objects.create(
                    makerspace=world.space, request=request, requester=world.actor, target_type="product",
                    target_id=_product(world).pk, target_label="D07 census loan",
                    source=PublicToolLoan.Source.ADMIN_DIRECT)
        except Exception as exc:
            raise _unsupported(operation, "direct loan could not be created", exc) from exc
        world.objects["d07b_direct_loan"] = row
    return {"loan_id": row.pk}


def service_state_machine(operation, world):
    """The service-state LIST is one row per ACTIVE machine the actor may act on; prove the census machine qualifies."""
    if operation.bare_name != "admin-service-state" or operation.method != "GET":
        return {}
    from apps.accounts import rbac
    from apps.machines.models import Machine
    from apps.maintenance.repairs import authority
    from tests.census.adapters.d07_models import local_row
    machine = local_row(Machine, world)
    ok = authority.may_act_on_subject(world.actor, world.space.pk, rbac.Action.SET_SERVICE_STATE, "machine", machine)
    if not (machine.is_active and ok):
        from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
        raise UnsupportedAdapter(f"{operation.key}: census machine not listable: is_active={machine.is_active} "
                                 f"may_act={ok} makerspace={machine.makerspace_id}=={world.space.pk}")
    return {}


# 1290 sweep: share one current kit and its revision across the flag and version commands; backend/apps/inventory/equipment_kit_services.py:44-75
KIT_MUTATIONS = frozenset({"equipment-kit-archive", "equipment-kit-publication", "equipment-kit-version"})


def equipment_kit(operation, world):
    if operation.bare_name not in KIT_MUTATIONS:
        return {}
    if "d07_equipment_kit" not in world.objects:
        from apps.inventory.equipment_kit_services import create_template
        from apps.tenant_migration.gate_runtime import boundary_tenant_write

        lines = [{"product_id": _product(world).pk, "quantity_per_person": 1, "kind": "returnable"}]
        with boundary_tenant_write(world.space.pk):
            kit, version = create_template(actor=world.actor, makerspace_id=world.space.pk,
                                           name="D07 workshop kit", lines=lines)
        world.objects.update(d07_equipment_kit=kit, d07_equipment_kit_version=version)
    return {"kit_id": world.objects["d07_equipment_kit"].pk}


BUILDERS = (issue_stage, service_state_machine, direct_loan_context, work_order, subject_schedule, incident,
            failed_replay, replay_list, booking_context_request, equipment_kit)


def route_facts(operation, world):
    """Body facts the sampler cannot derive (real row ids, state-dependent values)."""
    name, facts = operation.bare_name, {}
    if name in KIT_MUTATIONS:
        equipment_kit(operation, world)
        kit = world.objects["d07_equipment_kit"]
        facts = {"expected_revision": kit.revision}
        if name == "equipment-kit-version":
            version = world.objects["d07_equipment_kit_version"]
            lines = [{**line, "quantity_per_person": 2} for line in version.lines]
            facts.update(name=kit.name, lines=lines)
        else:
            facts["archived" if name == "equipment-kit-archive" else "published_for_contexts"] = True
    elif name == "admin-issues" and operation.method == "POST":
        facts = {"subject_type": PRODUCT, "subject_id": _product(world).pk, "title": "D07 opened repair"}
    elif name == "admin-issue-unassign":
        row = issue_stage(operation, world) and world.objects["d07b_issue:assigned"]
        facts = {"assignment_id": row.assignments.first().pk}
    elif name == "admin-issue-assign":
        facts = {"myself": True, "contact_id": None}
    elif name == "admin-issue-parts":
        facts = {"kind": "needed", "name": "D07 part", "quantity": 1, "product_id": None}
    elif name == "admin-issue-work-log":
        facts = {"kind": "remark", "note": "D07 census note"}
    elif name == "admin-issue-dispatch":
        facts = {"contact_ids": [_contact(operation, world).pk], "channels": ["email"], "note": ""}
    elif name == "admin-service-state" and operation.method == "POST":
        from apps.bookings.models import BookableSpace
        from tests.census.adapters.d07_models import local_row
        facts = {"subject_type": "bookable_space", "subject_id": local_row(BookableSpace, world).pk,
                 "in_service": False, "mode": "block", "issue_id": None}
    elif name == "admin-subject-maintenance" and operation.method == "POST":
        facts = {"subject_type": PRODUCT, "subject_id": _product(world).pk, "description": "D07 schedule",
                 "interval_days": 30, "next_due": (date.today() + timedelta(days=30)).isoformat()}
    elif name == "admin-work-orders" and operation.method == "POST":
        facts = {"subject_type": PRODUCT, "subject_id": _product(world).pk, "title": "D07 opened order"}
    elif name == "admin-work-order-status":
        facts = {"status": "in_progress"}
    elif name == "admin-work-order-assign":
        facts = {"assignee_id": world.actor.pk}
    elif name == "admin-incident-detail" and operation.method == "PATCH":
        facts = {"resolution_note": "D07 census"}
    elif name == "admin-incident-action-detail":
        facts = {"done": True}
    elif name in {"admin-request-booking-context", "admin-direct-loan-booking-context"} and operation.method in {"PUT", "DELETE"}:
        from apps.bookings.models import Booking
        from tests.census.adapters.d07_models import local_row
        # ContextCAS: the generation is the space's current one, the revision of a request with no context is 0.
        facts = {"expected_generation": str(world.space.loan_context_generations["bookings"]), "expected_revision": 0}
        if operation.method == "PUT":
            facts["booking_id"] = local_row(Booking, world).pk
    elif name == "contextual-request-staff":
        from uuid import uuid4
        from apps.bookings.models import Booking
        from tests.census.adapters.d07_models import local_row
        booking = local_row(Booking, world)
        if world.objects.get("d07b_member") is None:  # the borrower is an ACTIVE community member (the booking's member)
            from tests.fixed_roles.helpers import staff_account
            from apps.tenant_migration.gate_runtime import boundary_tenant_write
            with boundary_tenant_write(world.space.pk):
                world.objects["d07b_member"] = staff_account(world.space, "d07b-ctx-member", "member")
                Booking.objects.filter(pk=booking.pk).update(member=world.objects["d07b_member"])
            booking.refresh_from_db()
        facts = {"operation_id": str(uuid4()), "booking_id": booking.pk, "event_registration_id": None,
                 "borrower_id": booking.member_id, "items": [{"product_id": _product(world).pk, "quantity": 1}]}
    elif name == "staff-kit-preview":
        # The list needs a result witness: an item whose kit definition (a stored config field, canonical UUID key) has one component.
        from uuid import uuid4
        product = _product(world)
        from apps.tenant_migration.gate_runtime import boundary_tenant_write
        with boundary_tenant_write(world.space.pk):
            product.kit_components = [{"key": str(uuid4()), "label": "D07 lead", "quantity": 1}]
            product.save(update_fields=["kit_components"])
        stored = type(product).objects.get(pk=product.pk).kit_components
        if not stored:
            from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
            raise UnsupportedAdapter(f"{operation.key}: the kit definition was not stored on product {product.pk}")
        facts = {"phase": "issue", "items": [{"product_id": product.pk, "quantity": 1}]}
    return facts

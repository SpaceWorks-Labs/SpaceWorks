"""Machine documents, media, operators, stock and session controls."""
from datetime import timedelta
from decimal import Decimal


DOCUMENTS = "admin-machine-documents"
IMAGE = "admin-machine-image"
ERRORS = ("admin-machine-error-logs", "GET")
OPERATORS = "admin-machine-operators"
OPERATOR_PATCH = ("admin-machine-operator-detail", "PATCH")
POOL_LIST = ("admin-machine-service-printer-pools", "GET")
POOL_ADJUST = ("admin-machine-service-printer-pool-adjustments", "POST")
USAGE = "admin-machine-service-printer-typed-manual-usage"
SESSIONS = "admin-machine-sessions"
SESSION = "admin-machine-session-"
IMAGES = {(IMAGE, method) for method in ("POST", "PUT")}
DOCUMENT_CASES = {(DOCUMENTS, method) for method in ("GET", "POST")}
OPERATOR_CASES = {(OPERATORS, "GET"), (OPERATORS, "POST"), OPERATOR_PATCH}
POOL_CASES = {POOL_LIST, POOL_ADJUST, (USAGE, "GET"), (USAGE, "POST")}
SESSION_CASES = {(SESSIONS, "POST"), *((SESSION + edge, "POST") for edge in ("amend", "assign", "confirm"))}
CASES = IMAGES | DOCUMENT_CASES | OPERATOR_CASES | POOL_CASES | SESSION_CASES | {ERRORS}


def machine_command(case, world, objects):
    from apps.machines import services, storage
    from tests.census.adapters.d07_state_builders import png_bytes
    from tests.census.adapters.d07_subject_builders_r14c import MACHINE_PDF
    from tests.census.adapters.d07_sweep_batch06_events import member
    from tests.census.adapters.d07_sweep_batch06_media import stage_cover
    from tests.census.adapters.d07_sweep_batch07_equipment import local_machine, machine_document

    name, method = case
    machine = local_machine(world)
    bindings = {"pk": machine.pk}
    if name == DOCUMENTS:
        # 1290 sweep: seed a real attached manual for GET and a reserved, staged PDF for POST; backend/apps/admin_api/views_machine_documents.py:96-139 and backend/apps/machines/services.py:234-257
        if method == "GET":
            return bindings, None, None, machine_document(world, machine)
        key = storage.machine_object_key(world.space.pk, storage.ext_for("application/pdf", "d07.pdf"))
        storage.presigned_upload(key, "application/pdf", exact_bytes=len(MACHINE_PDF))
        return bindings, {"object_key": key, "doc_type": "manual", "original_filename": "d07.pdf"}, None, machine
    if name == IMAGE:
        # 1290 sweep: reserve valid PNG bytes under the machine-specific public prefix; backend/apps/admin_api/views_machine_image.py:51-76,94-128
        body = (stage_cover(machine, "machine", objects) if method == "PUT" else
                {"content_type": "image/png", "filename": "d07.png", "size": len(png_bytes())})
        return bindings, body, None, machine
    if case == ERRORS:
        # 1290 sweep: list the machine's own recorded technical fault; backend/apps/admin_api/views_machines_actions.py:141-146 and backend/apps/machines/services.py:217-230
        row = services.log_error(machine, world.actor, "warning", "D07 spindle warning")
        return bindings, None, None, row

    # 1290 sweep: give assignment an active community member and patch an existing operator; backend/apps/admin_api/views_machine_operators.py:38-99 and backend/apps/machines/services.py:109-139
    target = member(world, "operator")
    if method in {"GET", "PATCH"}:
        row = services.assign_operator(machine, world.actor, target, "operate")
        if method == "GET":
            return bindings, None, None, row
        bindings["user_pk"] = target.pk
    return bindings, {"user_id": target.pk, "access_level": "manage"}, None, target


def pool_command(case, world):
    # 1290 sweep: seed scoped stock, debit a bounded correction and use the typed-usage writer for the list witness; backend/apps/admin_api/views_machine_service_printer.py:101-110,164-247 and backend/apps/machines/service_manual_usage.py:44-88
    from apps.machines.service_consumable_pools import create_pool, log_typed_manual_usage
    from tests.census.adapters.d07_sweep_batch08_jobs import new_machine

    if case in {POOL_LIST, POOL_ADJUST}:
        pool = create_pool(world.space, world.actor, material="D07 stock", initial_grams=100)
        if case == POOL_LIST:
            return {}, None, None, pool
        return {"pk": pool.pk}, {"quantity_delta": "-2.00", "reason": "D07 weighed stock"}, None, pool
    machine = new_machine(world)
    body = {"machine_id": machine.pk, "duration_minutes": 30, "outcome": "success", "metering_unit": "minutes"}
    if case == (USAGE, "POST"):
        return {}, body, None, machine
    row = log_typed_manual_usage(machine, world.actor, duration_minutes=30, outcome="success",
                                 metering_unit="minutes", percent_complete=100)
    return {}, None, {"machine_type_id": machine.machine_type_id}, row


def session_command(case, world):
    # 1290 sweep: admit a checked-in member to an idle machine, or close a reported session through the review writer; backend/apps/admin_api/views_machine_sessions.py:154-215 and backend/apps/machines/sessions_service.py:116-193
    from django.utils import timezone
    from apps.machines import sessions_service
    from apps.machines.models import MachineSession
    from apps.makerspaces.models import MakerspaceMembership
    from tests.census.adapters.d07_sweep_batch06_events import member
    from tests.census.adapters.d07_sweep_batch08_jobs import new_machine
    from tests.machines.session_helpers import check_in

    machine = new_machine(world)
    person = member(world, "session")
    if case == (SESSIONS, "POST"):
        membership = MakerspaceMembership.objects.get(makerspace=world.space, user=person)
        check_in(world.space, membership)
        return {}, {"machine_id": machine.pk, "member_id": person.pk}, None, machine

    name, _method = case
    row = MachineSession.objects.create(makerspace=world.space, machine=machine, machine_type=machine.machine_type,
        member=None if name == SESSION + "assign" else person, source=MachineSession.Source.DEVICE,
        started_at=timezone.now() - timedelta(minutes=20))
    row = sessions_service.stop(row, actor=world.actor, reason=MachineSession.StopReason.DEVICE, minutes=20, flag=True)
    body = {SESSION + "amend": {"minutes": 25, "reason": "D07 timing correction"},
            SESSION + "assign": {"member_id": person.pk, "reason": "D07 verified operator"}}.get(name)
    return {"pk": row.pk}, body, None, row


def command(op, world, objects):
    case = op.bare_name, op.method
    if case in POOL_CASES:
        return pool_command(case, world)
    if case in SESSION_CASES:
        return session_command(case, world)
    return machine_command(case, world, objects)


def assert_control(op, prepared, response, witness):
    # 1290 sweep: prove the specific machine row, upload or session change in addition to the schema witness; backend/apps/admin_api/views_machine_documents.py:96-139, views_machine_service_printer.py:164-247 and backend/apps/machines/serializers_sessions.py:52-81,119-142
    name, method = case = op.bare_name, op.method
    data, body = response.data, prepared.body
    if case in {(DOCUMENTS, "GET"), ERRORS, (OPERATORS, "GET"), POOL_LIST, (USAGE, "GET")}:
        rows = data["results"] if case in {ERRORS, (USAGE, "GET")} else data  # decision 2096: paged envelope
        assert witness.pk in {row["id"] for row in rows}
    elif case == (DOCUMENTS, "POST"):
        from tests.census.adapters.d07_subject_builders_r14c import MACHINE_PDF

        assert data["id"] > 0
        assert (data["doc_type"], data["original_filename"], data["content_type"], data["size_bytes"]) == (
            "manual", body["original_filename"], "application/pdf", len(MACHINE_PDF))
    elif case in IMAGES:
        from apps.inventory import public_image_storage as storage

        if method == "POST":
            key = data["object_key"]
            assert key.startswith(f"machine/{witness.makerspace_id}/") and key.endswith(".png")
            from tests.census.adapters.d07_sweep_batch06_media import staging_locator

            _, staged = staging_locator(key)
            assert data.get("fields", {}).get("key") == staged or data["url"].endswith("/" + staged)
        else:
            assert (data["id"], data["image_url"]) == (witness.pk, storage.public_url(body["object_key"]))
    elif case in OPERATOR_CASES:
        assert (data["user"], data["access_level"]) == (witness.pk, body["access_level"])
    elif case == POOL_ADJUST:
        assert (data["id"], Decimal(data["remaining_grams"])) == (
            witness.pk, witness.remaining_grams + Decimal(body["quantity_delta"]))
    elif name == USAGE:
        assert data["id"] > 0
        assert (data["machine_id"], data["duration_minutes"], data["outcome"]) == (
            witness.pk, body["duration_minutes"], body["outcome"])
    elif name == SESSIONS:
        assert data["id"] > 0
        assert (data["machine_id"], data["member_id"], data["status"]) == (witness.pk, body["member_id"], "live")
    else:
        edge = name.removeprefix(SESSION)
        kind = "correct" if edge == "amend" else edge
        assert data["id"] == witness.pk and [row["kind"] for row in data["amendments"]] == [kind]
        expected_state = ("closed", False) if edge == "confirm" else ("review", True)
        assert (data["status"], data["needs_review"]) == expected_state
        if edge == "amend":
            assert data["minutes"] == body["minutes"]
        if edge == "assign":
            assert data["member_id"] == body["member_id"]

"""Machine and maintenance controls that require an existing lifecycle witness."""
from datetime import timedelta
from decimal import Decimal


RELEASE = ("admin-machine-tagout-release", "POST")
SESSION_SETTINGS = ("admin-machine-type-session-settings", "PUT")
USAGE = ("admin-machine-usage", "GET")
WARRANTY = ("admin-machine-warranty", "GET")
OVERDUE = ("admin-maintenance-overdue", "GET")
PRESIGN = ("admin-maintenance-log-document-presign", "POST")
FINALIZE = ("admin-maintenance-log-document-finalize", "POST")
DOCUMENTS = {PRESIGN, FINALIZE}
CASES = DOCUMENTS | {RELEASE, SESSION_SETTINGS, USAGE, WARRANTY, OVERDUE}


def command(case, world):
    from django.utils import timezone
    from apps.machines import services as machines, tagout
    from apps.maintenance import services, storage
    from apps.makerspaces.local_time import to_local
    from apps.warranty.services import upsert_warranty
    from tests.census.adapters.d07_subject_builders_r14c import MACHINE_PDF
    from tests.census.adapters.d07_sweep_batch07_equipment import local_machine

    machine = local_machine(world)
    bound = {"pk": machine.pk}
    if case == RELEASE:
        # 1290 sweep: release a live safety hold through the tag-out writer; backend/apps/machines/tagout.py:84-128
        row = tagout.tag_out(machine, world.actor, "D07 service isolation")
        return bound, {"note": "D07 service completed"}, row
    if case == SESSION_SETTINGS:
        # 1290 sweep: address the home type and force a real settings change; backend/apps/admin_api/views_machine_session_settings.py:26-34,46-63
        from apps.machines.job_policy import policy_for

        policy = policy_for(world.space, machine.machine_type)
        minutes = 90 if policy.session_max_minutes != 90 else 120
        return {"type_id": machine.machine_type_id}, {"session_max_minutes": minutes}, machine
    if case == USAGE:
        # 1290 sweep: populate the machine's usage ledger; backend/apps/admin_api/views_machines_actions.py:97-100,112-125
        return bound, None, machines.log_usage(machine, world.actor, Decimal("1.25"), "D07 usage")
    today = to_local(world.space, timezone.now()).date()
    if case == WARRANTY:
        # 1290 sweep: seed a scoped warranty through the warranty writer; backend/apps/warranty/views.py:85-90,103-110
        warranty, _ = upsert_warranty(world.actor, machine=machine, data={"purchased_on": today,
            "warranty_expires_on": today + timedelta(days=365), "vendor_name": "D07 vendor"})
        return bound, None, warranty
    if case == OVERDUE:
        # 1290 sweep: set an active schedule overdue in the space's calendar; backend/apps/maintenance/views_overdue.py:33-47
        return {}, None, services.create_schedule(machine, actor=world.actor, description="D07 inspection",
            interval_days=30, next_due=today - timedelta(days=1))

    # 1290 sweep: issue valid PDF input and a reservation within this log's exact machine prefix; backend/apps/maintenance/views_documents.py:51-94
    log = services.log_maintenance(machine, actor=world.actor, summary="D07 service log")
    body = {"filename": "d07-maintenance.pdf", "content_type": "application/pdf", "size": len(MACHINE_PDF)}
    if case == FINALIZE:
        key = storage.log_document_object_key(world.space.pk, machine.pk, "pdf")
        storage.presigned_upload(key, body["content_type"], exact_bytes=body["size"])
        body = {"object_key": key}
    return {"pk": log.pk}, body, log


def assert_control(case, prepared, response, witness):
    # 1290 sweep: require the addressed row or exact typed change as well as the declared schema; backend/apps/machines/views_tagout.py:54-60,97-102 and backend/apps/maintenance/views_documents.py:51-94
    data = response.data
    if case == RELEASE:
        assert (data["tagged_out"], data["current"]) == (False, None)
        row = next(row for row in data["history"] if row["id"] == witness.pk)
        assert row["ended_at"]
    elif case == SESSION_SETTINGS:
        assert data == prepared.body
    elif case == USAGE:
        assert witness.pk in {row["id"] for row in data["results"]}  # decision 2096: paged envelope
    elif case == WARRANTY:
        assert (data["id"], data["machine_id"]) == (witness.pk, witness.machine_id)
    elif case == OVERDUE:
        assert (witness.pk, witness.machine_id) in {(row["id"], row["machine_id"]) for row in data["results"]}
    elif case == PRESIGN:
        key, upload = data["object_key"], data["upload"]
        assert key.startswith(f"machines/{witness.machine.makerspace_id}/{witness.machine_id}/logs/")
        assert key.endswith(".pdf")
        assert upload.get("fields", {}).get("key") == f"staging/{key}" or upload["url"].endswith(f"/staging/{key}")
    else:
        from tests.census.adapters.d07_subject_builders_r14c import MACHINE_PDF

        assert (data["log_id"], data["object_key"], data["size_bytes"]) == (
            witness.pk, prepared.body["object_key"], len(MACHINE_PDF))

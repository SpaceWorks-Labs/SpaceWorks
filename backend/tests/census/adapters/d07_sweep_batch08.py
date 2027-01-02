"""Route-local machine fixtures for both transports of the D07 role matrix."""
from contextlib import contextmanager
from dataclasses import replace
from functools import partial

from tests.census.adapters import d07_sweep_batch08_equipment as equipment
from tests.census.adapters import d07_sweep_batch08_jobs as jobs


FILES = "admin-machine-service-file-"
PRESIGN = (FILES + "presign", "POST")
FINALIZE = (FILES + "finalize", "POST")
DOWNLOAD = (FILES + "url", "GET")
DELETE = (FILES + "detail", "DELETE")
FILE_CASES = {PRESIGN, FINALIZE, DOWNLOAD, DELETE}
PRIVATE_STORAGE = FILE_CASES | equipment.DOCUMENT_CASES
CASES = jobs.CASES | equipment.CASES | FILE_CASES


def declaration():
    from tests.census.adapters.d07_subject_builders_r14c import MACHINE_PDF

    return {"filename": "d07.pdf", "content_type": "application/pdf", "size": len(MACHINE_PDF)}


def stage(job, actor):
    # 1290 sweep: reserve the staged PDF as the same actor whose HTTP request will finalize it; backend/apps/machines/service_storage.py:58-84 and service_storage_attach.py:19-55
    from apps.machines.service_storage import create_staged_file
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    with boundary_tenant_write(job.makerspace_id):
        return create_staged_file(job, actor=actor, **declaration())[0]


def file_command(case, world):
    # 1290 sweep: locate a genuine local job and bind each file route to its required staged or attached state; backend/apps/admin_api/views_machine_service_files.py:40-64,103-169
    from apps.machines.service_storage import finalize_file
    from tests.census.adapters.d07_sweep_batch06_events import member

    machine = jobs.new_machine(world)
    queue = jobs.queue_for(world, machine)
    job = jobs.make_job(world, machine, member(world, "service-file"), queue=queue)
    if case == PRESIGN:
        return {"pk": job.pk}, declaration(), None, job
    row = stage(job, world.actor)
    if case == FINALIZE:
        return {"pk": job.pk}, {"file_id": row.pk}, None, job
    if case == DOWNLOAD:
        row = finalize_file(job, file_id=row.pk, actor=world.actor)
    return {"pk": row.pk}, None, None, row


def prepare_control(op, world, transport, objects):
    # 1290 sweep: feed reviewed live selectors and bodies into the existing serializer and transport factory; backend/apps/admin_api/views_machine_jobs.py:60-70,167-199
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_factory import prepare
    from tests.census.adapters.d07_sweep_batch07 import _validated_body

    case = op.bare_name, op.method
    with boundary_tenant_write(world.space.pk):
        if case in jobs.CASES:
            bindings, body, query, witness = jobs.command(op, world)
        elif case in FILE_CASES:
            bindings, body, query, witness = file_command(case, world)
        else:
            bindings, body, query, witness = equipment.command(op, world, objects)
    constructor = partial(_validated_body, body) if body is not None else None
    prepared = prepare(op, world, transport=transport, values=body, bindings=bindings, constructor=constructor)
    return (replace(prepared, query=query) if query is not None else prepared), witness


def for_actor(op, prepared, witness, actor):
    # 1290 sweep: give each admitted file finalizer its own upload and keep denied roles on the original witness; backend/apps/machines/service_storage_attach.py:19-43
    if (op.bare_name, op.method) == FINALIZE:
        return replace(prepared, body={"file_id": stage(witness, actor).pk})
    return prepared


@contextmanager
def restore_storage(op, objects):
    # 1290 sweep: restore the test bucket alongside the rolled-back reservation or attachment row; backend/apps/machines/service_storage.py:161-184 and backend/apps/inventory/public_image_promotion.py:55-79
    if (op.bare_name, op.method) not in PRIVATE_STORAGE | equipment.IMAGES:
        yield
        return
    previous = objects.copy()
    try:
        yield
    finally:
        objects.clear()
        objects.update(previous)


def assert_control(op, prepared, response, witness):
    case = op.bare_name, op.method
    if case in jobs.CASES:
        jobs.assert_control(op, prepared, response, witness)
    elif case in equipment.CASES:
        equipment.assert_control(op, prepared, response, witness)
    elif case in FILE_CASES:
        # 1290 sweep: prove the presign only exposes staging and a download names the attached final key; backend/apps/admin_api/views_machine_service_files.py:103-169 and backend/apps/machines/service_storage.py:102-111,215-222
        from apps.machines.service_storage import staging_key

        data = response.data
        if case == PRESIGN:
            assert data["file_id"] > 0
            upload = data["upload"]
            key = upload.get("fields", {}).get("key") or upload["url"].removeprefix("https://storage.example.test/")
            assert key.startswith(staging_key(f"machine/{witness.makerspace_id}/queue-{witness.queue_id}/service/"))
        elif case == FINALIZE:
            assert data == {"file_id": prepared.body["file_id"]}
        elif case == DOWNLOAD:
            assert data["url"] == f"https://storage.example.test/{witness.object_key}"

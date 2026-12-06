"""CX9 WP2: public/native job payload max/+1 and atomic file-attachment refusal."""
import pytest

from apps.audit.models import AuditLog
from apps.machines.models import MachineServiceRequest, ServiceRequestFile
from apps.machines.service_storage import ServiceObjectValidationResult
from apps.payments.models import Payment
from tests.machines.member_support_cx11b_g2 import member_world
from tests.machines.route_support_cx11b_g2 import command
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_machine_service]
BOUNDS = [("copies", 999), ("title", 200), ("material_note", 200),
          ("member_estimate_minutes", 100000), ("file_ids", 20)]


def staged(w, owner=None, index=0):
    return ServiceRequestFile.objects.create(makerspace=w.space, queue=w.queue, owner_user_id=(owner or w.member).pk,
        kind="model", object_key=f"machine-service/{w.space.pk}/wp2-{index}.svg", original_filename="تصميم.svg",
        content_type="image/svg+xml", file_policy_name="maker_formats")


def snapshot():
    return [list(model.objects.order_by("pk").values()) for model in
            (MachineServiceRequest, ServiceRequestFile, Payment, AuditLog)]


def body(w, files):
    return {"queue_id": w.queue.pk, "title": "تصميم 🔧 <script>text only</script>", "file_ids": [f.pk for f in files],
            "acknowledgements": {"pickup_policy": True, "failure_policy": True, "own_content": True}}


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("field,maximum", BOUNDS)
@pytest.mark.parametrize("excess", [0, 1], ids=["maximum", "maximum-plus-one"])
def test_job_submission_fixed_payload_bounds_preserve_files_and_exact_audit(native, field, maximum, excess, monkeypatch):
    w = member_world(native)
    files = [staged(w, index=i) for i in range(maximum + excess if field == "file_ids" else 1)]
    data = body(w, files)
    if field in {"title", "material_note"}:
        data[field] = "界" * (maximum + excess)
    elif field != "file_ids":
        data[field] = maximum + excess
    monkeypatch.setattr("apps.machines.job_files.validate_job_object", lambda f:
                        ServiceObjectValidationResult(size=10, content_type=f.content_type))
    before = snapshot()
    if excess:
        with no_domain_writes():
            response = command(w.client, "public-machine-job-submit", "post", [w.space.slug], data)
        # DRF keeps field-keyed validation errors; pin the actual field code as well as status.
        assert response.status_code == 400
        assert response.data[field][0].code == ("max_length" if field in {"title", "material_note", "file_ids"} else "max_value")
        assert snapshot() == before
        return
    response = command(w.client, "public-machine-job-submit", "post", [w.space.slug], data)
    assert response_pair(response) == (201, None), response.data
    row = MachineServiceRequest.objects.get(public_token=response.data["public_token"])
    assert (row.member_id, row.status, row.title) == (w.member.pk, "pending", data["title"])
    if field not in {"file_ids", "title"}:
        assert getattr(row, field) == data[field]
    assert ServiceRequestFile.objects.filter(service_request=row, size_bytes=10).count() == len(files)
    assert AuditLog.objects.filter(makerspace=w.space, action="machine_service.file_attached").count() == len(files)
    assert AuditLog.objects.filter(makerspace=w.space, action="machine_service.submitted").count() == 1
    assert Payment.objects.filter(makerspace=w.space).count() == 0


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("field,value,code", [("copies", 0, "min_value"), ("copies", -1, "min_value"),
    ("copies", "many", "invalid"), ("member_estimate_minutes", 0, "min_value"),
    ("file_ids", [0], "min_value")])
def test_invalid_intake_values_have_exact_field_codes_and_no_write(native, field, value, code):
    w = member_world(native)
    data = body(w, [staged(w)])
    data[field] = value
    before = snapshot()
    with no_domain_writes():
        response = command(w.client, "public-machine-job-submit", "post", [w.space.slug], data)
    assert response.status_code == 400
    errors = response.data[field][0] if field != "file_ids" else response.data[field][0][0]
    assert errors.code == code
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_later_foreign_owner_file_rolls_back_job_first_attachment_money_and_audits(native, monkeypatch):
    w = member_world(native)
    files = [staged(w), staged(w, owner=w.bystander, index=1)]
    monkeypatch.setattr("apps.machines.job_files.validate_job_object", lambda f:
                        ServiceObjectValidationResult(size=10, content_type=f.content_type))
    before = snapshot()
    response = command(w.client, "public-machine-job-submit", "post", [w.space.slug], body(w, files))
    assert response.status_code == 400
    assert response.data["file_id"].code == "invalid_attachment"
    assert snapshot() == before
    assert MachineServiceRequest.objects.filter(makerspace=w.space).count() == 0
    assert ServiceRequestFile.objects.filter(service_request__isnull=False).count() == 0


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_duplicate_file_ids_attach_once_and_charge_storage_once(native, monkeypatch):
    from apps.makerspaces.models import Makerspace
    w = member_world(native)
    file = staged(w)
    data = body(w, [file, file])
    monkeypatch.setattr("apps.machines.job_files.validate_job_object", lambda f:
                        ServiceObjectValidationResult(size=10, content_type=f.content_type))
    original = Makerspace.objects.get(pk=w.space.pk).storage_bytes_used
    response = command(w.client, "public-machine-job-submit", "post", [w.space.slug], data)
    assert response_pair(response) == (201, None)
    assert ServiceRequestFile.objects.filter(service_request__isnull=False).count() == 1
    assert Makerspace.objects.get(pk=w.space.pk).storage_bytes_used == original + 10
    assert AuditLog.objects.filter(makerspace=w.space, action="machine_service.file_attached").count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("key", ["machine_service_open", "machine_service_submit", "machine_jobs_monthly", "print"])
@pytest.mark.parametrize("pair", [("queue", "machine"), ("queue", "reprint"), ("machine", "reprint")])
def test_mixed_intake_and_reprint_creators_share_every_last_slot(key, pair, settings):
    from django.db import connection
    from apps.machines.public_printer_service import _kernel_payload
    from apps.machines.service_workflow import create_reprint, submit
    from tests.limits_0120.creator_races_cx7 import race_creators
    from tests.machines.eta_helpers import world
    from tests.machines.test_reprint_quota_creators_cx7 import used
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    settings.MANAGED_PLANS_ENABLED = False
    w = world("wp2-mixed-job-creators", printing=key == "print")
    payload = _kernel_payload(w.queue, {}) if key == "print" else {}
    root = MachineServiceRequest.objects.create(makerspace=w.space, queue=w.queue, requester=w.staff,
        status="completed", title="Original", capability_payload=payload, estimated_minutes=1)
    maximum = 1 if key == "machine_service_open" else 2
    w.space.resource_limit_overrides = {key: maximum}
    w.space.save(update_fields=["resource_limit_overrides"])

    def create(index):
        if pair[index] == "reprint":
            return create_reprint(root, w.staff)
        target = w.queue if pair[index] == "queue" else w.machines[0]
        return submit(target, w.staff, actor=w.staff, title="Mixed creator", requester_name="Staff",
                      contact_email=w.staff.email, contact_phone="", capability_payload=payload)

    refusal = (409, "machine_jobs_monthly_quota_reached") if key == "machine_jobs_monthly" else (400, "limit_reached")
    assert race_creators(create) == [(201, "created"), refusal]
    assert used(w.space, key) == maximum
    assert MachineServiceRequest.objects.filter(makerspace=w.space).count() == 2
    assert sum(AuditLog.objects.filter(makerspace=w.space, action=action).count()
               for action in ("machine_service.submitted", "machine_service.reprint_created")) == 1

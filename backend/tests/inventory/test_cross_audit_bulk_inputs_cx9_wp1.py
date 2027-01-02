"""Round 2: malformed import values refuse before any inventory/job/audit write."""
import io
import json

import openpyxl
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.admin_api.models import BulkImportJob
from apps.audit.models import AuditLog
from apps.inventory.models import InventoryProduct
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import ROLES, role_client
from tests.fixed_roles.helpers import staff_account
from tests.inventory.test_cross_audit_bulk_limits_cx9_wp1 import ROUTES, snapshot
from tests.modules.switch_matrix_object_helpers import object_world, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_bulk_import]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("route", ROUTES[:2])
@pytest.mark.parametrize("field,value,message", [
    ("name", [], "Must be a string."), ("name", {}, "Must be a string."),
    ("total_quantity", [1], "Must be an integer."),
    ("available_quantity", {"value": 1}, "Must be an integer."),
])
def test_nested_row_values_report_exact_row_errors_without_500_or_writes(native, route, field, value, message):
    space, client, _ = object_world(native)
    row = {"name": "Meter", "total_quantity": 1, "available_quantity": 1, field: value}
    # A bad total must not additionally fail the independent bucket sum rule.
    if field == "total_quantity":
        row["available_quantity"] = 0
    before = snapshot()
    with no_domain_writes():
        response = client.post(reverse(route, args=[space.pk]), {"rows": [row]}, format="json")
    assert response_pair(response) == (200, None)
    assert response.data["valid"] is False
    assert response.data["errors"] == [{"row": 2, "code": "invalid_row", "errors": {field: message}}]
    assert response.data["rows"][0]["action"] == "error"
    if route.endswith("apply"):
        assert response.data["applied"] is False
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("value", [[1], [None], [["name"]], ["row"], {"name": "row"}])
def test_json_upload_requires_a_list_of_row_objects_on_every_creator(native, route, value):
    space, client, _ = object_world(native)
    before = snapshot()
    with no_domain_writes():
        response = client.post(reverse(route, args=[space.pk]), {
            "mode": "apply", "file": SimpleUploadedFile("stock.json", json.dumps(value).encode())}, format="multipart")
    assert response.status_code == 400
    assert response.data == {"file": "JSON import must be a list of row objects."}
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("encoding", ["json", "csv", "tsv", "xlsx"])
def test_uploaded_5001_rows_refuse_on_every_creator_without_enqueue(native, route, encoding):
    space, client, _ = object_world(native)
    if encoding == "json":
        data = json.dumps([{"name": "Meter", "total_quantity": 1, "available_quantity": 1}] * 5001).encode()
    elif encoding == "xlsx":
        book = openpyxl.Workbook(write_only=True)
        sheet = book.create_sheet()
        sheet.append(["name", "total_quantity", "available_quantity"])
        for _ in range(5001):
            sheet.append(["Meter", 1, 1])
        buffer = io.BytesIO()
        book.save(buffer)
        data = buffer.getvalue()
    else:
        sep = "\t" if encoding == "tsv" else ","
        data = (sep.join(["name", "total_quantity", "available_quantity"]) + "\n" +
                (sep.join(["Meter", "1", "1"]) + "\n") * 5001).encode()
    before = snapshot()
    with no_domain_writes():
        response = client.post(reverse(route, args=[space.pk]), {
            "mode": "apply", "file": SimpleUploadedFile(f"stock.{encoding}", data)}, format="multipart")
    assert response.status_code == 400
    assert response.data == {"file": "Bulk import is limited to 5000 rows."}
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("slug", ROLES)
@pytest.mark.parametrize("route", ROUTES)
def test_every_import_creator_requires_inventory_authority(native, slug, route, monkeypatch):
    space, _, _ = object_world(native)
    actor = staff_account(space, "wp1-import-actor", slug)
    client = role_client(actor, space, native, slug == "member")
    monkeypatch.setattr("apps.admin_api.views_bulk.dispatch", lambda *args: None)
    before = snapshot()
    audits = AuditLog.objects.count()
    response = client.post(reverse(route, args=[space.pk]), {
        "mode": "apply", "rows": [{"name": "أداة 🔧", "total_quantity": 2, "available_quantity": 2}]}, format="json")
    if slug not in {"space_manager", "inventory_manager"}:
        # A plain web member has no staff standing here: the space is not there for them.
        assert response_pair(response) == (
            (403, "permission_denied") if native or slug != "member" else (404, "not_found"))
        assert snapshot() == before
    elif route.endswith("preview"):
        assert response_pair(response) == (200, None)
        assert response.data["summary"] == {"create": 1, "update": 0, "errors": 0, "warnings": 0, "total": 1}
        assert snapshot() == before
    elif route.endswith("apply"):
        assert response_pair(response) == (200, None)
        assert (response.data["created"], response.data["updated"], response.data["applied"]) == (1, 0, True)
        product = InventoryProduct.objects.get(makerspace=space)
        assert (product.name, product.total_quantity, product.available_quantity) == ("أداة 🔧", 2, 2)
        assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ["inventory.bulk_imported"]
    else:
        assert response_pair(response) == (201, None)
        job = BulkImportJob.objects.get(pk=response.data["id"])
        assert (job.actor_id, job.status, len(job.rows)) == (actor.pk, "pending", 1)
        assert InventoryProduct.objects.filter(makerspace=space).count() == 0
        assert AuditLog.objects.count() == audits


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("column", [["name"], {"column": "name"}, 1, True])
def test_non_text_mapping_columns_are_refused_before_preview_or_job_creation(native, route, column):
    space, client, _ = object_world(native)
    before = snapshot()
    with no_domain_writes():
        response = client.post(reverse(route, args=[space.pk]), {
            "mode": "apply", "rows": [{"name": "Meter", "total_quantity": 1, "available_quantity": 1}],
            "mapping": {"name": column}}, format="json")
    assert response.status_code == 400
    assert response.data == {"mapping": {"name": "Must be a string."}}
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("revocation", ["restricted", "suspended", "inactive", "role_revoked"])
def test_queued_import_rechecks_actor_before_rows_and_keeps_failed_replay_inert(native, revocation, monkeypatch):
    from django.utils import timezone
    from apps.admin_api.tasks import process_bulk_import_job
    from apps.makerspaces.models import MakerspaceMembership
    from tests.operations.route_support_cx11b_g4 import snapshot as domain_snapshot
    space, _, _ = object_world(native)
    actor = staff_account(space, "wp1-import-worker", "inventory_manager")
    client = role_client(actor, space, native)
    monkeypatch.setattr("apps.admin_api.views_bulk.dispatch", lambda *args: None)
    response = client.post(reverse("inventory-import-jobs", args=[space.pk]), {
        "mode": "apply", "rows": [{"name": "Queued meter", "total_quantity": 1, "available_quantity": 1}]}, format="json")
    assert response_pair(response) == (201, None)
    job = BulkImportJob.objects.get(pk=response.data["id"])
    assert job.status == "pending"
    if revocation == "role_revoked":
        MakerspaceMembership.staff_tracks.filter(user=actor, makerspace=space).update(status="revoked")
    elif revocation == "inactive":
        type(actor).objects.filter(pk=actor.pk).update(is_active=False)
    else:
        type(actor).objects.filter(pk=actor.pk).update(access_status=revocation)
    now = timezone.now()
    monkeypatch.setattr("apps.admin_api.tasks.timezone.now", lambda: now)
    before = domain_snapshot()
    process_bulk_import_job.run(job.pk)
    job.refresh_from_db()
    assert (job.status, job.error, job.created_count, job.updated_count, job.processed_rows, job.completed_at) == (
        "failed", "Requester authority changed.", 0, 0, 0, now)
    assert InventoryProduct.objects.filter(makerspace=space).count() == 0
    assert domain_snapshot() == before
    failed = snapshot()
    process_bulk_import_job.run(job.pk)
    assert snapshot() == failed


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("route", ROUTES[:2])
@pytest.mark.parametrize("field", ["name", "total_quantity", "available_quantity"])
def test_missing_required_row_field_is_a_precise_preview_error_with_no_partial_apply(native, route, field):
    space, client, _ = object_world(native)
    row = {"name": "Meter", "total_quantity": 1, "available_quantity": 1}
    row.pop(field)
    before = snapshot()
    with no_domain_writes():
        response = client.post(reverse(route, args=[space.pk]), {"rows": [row]}, format="json")
    assert response_pair(response) == (200, None)
    assert response.data["errors"] == [{"row": 2, "code": "invalid_row", "errors": {field: "This field is required."}}]
    assert response.data["valid"] is False
    if route.endswith("apply"):
        assert response.data["applied"] is False
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("route", ROUTES[:2])
@pytest.mark.parametrize("value", ["Infinity", "-Infinity", "NaN"])
def test_nonfinite_json_quantity_is_a_row_error_without_overflow_or_stock_write(native, route, value):
    space, client, _ = object_world(native)
    data = ('[{"name":"Meter","total_quantity":' + value + ',"available_quantity":0}]').encode()
    before = snapshot()
    with no_domain_writes():
        response = client.post(reverse(route, args=[space.pk]), {
            "file": SimpleUploadedFile("stock.json", data)}, format="multipart")
    assert response_pair(response) == (200, None)
    assert response.data["errors"] == [{"row": 2, "code": "invalid_row", "errors": {"total_quantity": "Must be an integer."}}]
    assert response.data["valid"] is False
    if route.endswith("apply"):
        assert response.data["applied"] is False
    assert snapshot() == before

"""CX9 WP1: real HTTP import size/row/column admission, exact refusal and no writes."""
import io
import json

import openpyxl
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.admin_api.models import BulkImportJob
from tests.modules.switch_matrix_object_helpers import object_world, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import snapshot as domain_snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_bulk_import]
ROUTES = ["inventory-import-preview", "inventory-import-apply", "inventory-import-jobs"]


def snapshot():
    # The shared domain snapshot deliberately omits admin_api job bookkeeping.
    return domain_snapshot(), list(BulkImportJob.objects.order_by("pk").values())


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("route", ROUTES)
def test_json_5001_rows_refused_before_enqueue_or_stock_write(native, route):
    space, client, _ = object_world(native)
    body = {"rows": [{"name": f"Tool {i}", "total_quantity": 1, "available_quantity": 1} for i in range(5001)], "mode": "apply"}
    before = snapshot()
    with no_domain_writes():
        response = client.post(reverse(route, args=[space.pk]), body, format="json")
    assert response.status_code == 400
    assert response.data == {"rows": ["Ensure this field has no more than 5000 elements."]}
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("encoding", ["rows", "json", "csv", "xlsx"])
def test_preview_accepts_exactly_5000_rows_without_creating_stock(native, encoding, monkeypatch):
    import sqlparse
    # The no-write guard flattens every token, including CTEs. Grouping is
    # unnecessary and exceeds sqlparse's 10,000-token budget for a legal IN
    # query with 5,000 names. Keep the same detector and authentication boundary.
    monkeypatch.setattr(sqlparse, "parse", lambda sql: tuple(sqlparse.engine.FilterStack().run(sql)))
    space, client, _ = object_world(native)
    rows = [{"name": f"Tool {i}", "total_quantity": 1, "available_quantity": 1} for i in range(5000)]
    if encoding == "rows":
        body, fmt = {"rows": rows}, "json"
    else:
        if encoding == "json":
            data = json.dumps(rows).encode()
        elif encoding == "csv":
            data = ("name,total_quantity,available_quantity\n" + "".join(f"Tool {i},1,1\n" for i in range(5000))).encode()
        else:
            book = openpyxl.Workbook(write_only=True)
            sheet = book.create_sheet()
            sheet.append(["name", "total_quantity", "available_quantity"])
            for row in rows:
                sheet.append(list(row.values()))
            buffer = io.BytesIO()
            book.save(buffer)
            data = buffer.getvalue()
        body, fmt = {"file": SimpleUploadedFile(f"stock.{encoding}", data)}, "multipart"
    before = snapshot()
    with no_domain_writes():
        response = client.post(reverse("inventory-import-preview", args=[space.pk]), body, format=fmt)
    assert response_pair(response) == (200, None)
    assert len(response.data["rows"]) == 5000
    assert [row["action"] for row in response.data["rows"]] == ["create"] * 5000
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("extra", [0, 1])
def test_import_upload_5mib_boundary_on_each_creator(native, route, extra, monkeypatch):
    space, client, _ = object_world(native)
    monkeypatch.setattr("apps.admin_api.views_bulk.dispatch", lambda *args: None)
    prefix = b'[{"name":"Bounded tool","total_quantity":1,"available_quantity":1}]'
    data = prefix + b" " * (5 * 1024 * 1024 + extra - len(prefix))
    body = {"file": SimpleUploadedFile("stock.json", data, content_type="application/json"), "mode": "apply"}
    before = snapshot()
    response = client.post(reverse(route, args=[space.pk]), body, format="multipart")
    if extra:
        assert response.status_code == 400
        assert response.data == {"file": ["Import file must be 5242880 bytes or smaller."]}
        assert snapshot() == before
    else:
        assert response_pair(response) == (201 if route.endswith("jobs") else 200, None)
        if route.endswith("jobs"):
            job = BulkImportJob.objects.get(pk=response.data["id"])
            assert (job.status, len(job.rows), job.rows[0]["name"]) == ("pending", 1, "Bounded tool")
        else:
            assert response.data["rows"][0]["action"] == "create"


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("columns", [100, 101])
def test_sheet_column_boundary_is_exact_and_refused_sheet_never_audits(native, columns):
    space, client, _ = object_world(native)
    book = openpyxl.Workbook(write_only=True)
    sheet = book.create_sheet()
    sheet.append([f"Column {i}" for i in range(columns)])
    sheet.append(["value"] * columns)
    buffer = io.BytesIO()
    book.save(buffer)
    before = snapshot()
    response = client.post(f"/api/v1/admin/makerspace/{space.pk}/inventory/import/sheet",
        {"file": SimpleUploadedFile("stock.xlsx", buffer.getvalue())}, format="multipart")
    if columns == 101:
        assert response.status_code == 400
        assert response.data == {"file": "Bulk import is limited to 100 columns."}
        assert snapshot() == before
    else:
        assert response_pair(response) == (200, None)
        assert response.data == {"rows": [{f"Column {i}": "value" for i in range(100)}]}

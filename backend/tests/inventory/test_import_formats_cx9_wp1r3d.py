"""Exercise every parser suffix, job mode/status and protected stock bucket."""
import ast
import csv
import inspect
import io
import json

import openpyxl
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.admin_api import bulk_import_parsers
from apps.admin_api.bulk_import_rows import QUANTITY_BUCKET_FIELDS
from apps.admin_api.models import BulkImportJob
from apps.admin_api.tasks import process_bulk_import_job
from apps.audit.models import AuditLog
from apps.inventory.models import InventoryProduct
from tests.inventory.test_import_census_cx9_wp1r3d import (
    CASES, ROW, domain, import_world, operations,
)
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_bulk_import]


def suffixes():
    tree = ast.parse(inspect.getsource(bulk_import_parsers.rows_from_upload))
    # CSV is the documented default branch, all explicit branches are discovered.
    return {".csv"} | {node.args[0].value for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        and node.func.attr == "endswith" and isinstance(node.args[0], ast.Constant)}


def upload(suffix, row):
    if suffix == ".json":
        data = json.dumps([row], ensure_ascii=False).encode()
    elif suffix == ".xlsx":
        book = openpyxl.Workbook()
        book.active.append(list(row))
        book.active.append(list(row.values()))
        stream = io.BytesIO()
        book.save(stream)
        book.close()
        data = stream.getvalue()
    else:
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=list(row), delimiter="\t" if suffix == ".tsv" else ",")
        writer.writeheader()
        writer.writerow(row)
        data = stream.getvalue().encode("utf-8-sig")
    return SimpleUploadedFile("../../أداة" + suffix, data)


def test_parser_mode_status_and_stock_bucket_cases_cannot_drift():
    assert suffixes() == {".csv", ".tsv", ".json", ".xlsx"}
    assert set(BulkImportJob.Mode.values) == {"apply", "preview"}
    assert set(BulkImportJob.Status.values) == {"pending", "running", "completed", "failed"}
    assert QUANTITY_BUCKET_FIELDS == {"total_quantity", "available_quantity", "reserved_quantity",
                                     "issued_quantity", "damaged_quantity", "lost_quantity", "needs_fix_quantity"}


@pytest.mark.parametrize("native", [False, True])
def test_every_uploaded_parser_and_creator_preserves_unicode_and_worker_replay(import_world):
    space, _, client, _, dispatched = import_world
    creators = [operation for operation in operations() if CASES[operation] in {"preview", "apply", "enqueue"}]
    assert len(creators) == 3
    for operation in creators:
        for suffix in sorted(suffixes()):
            with rolled_back():
                before = domain()
                audit_ids = set(AuditLog.objects.values_list("pk", flat=True))
                response = client.post(reverse(operation[0], args=[space.pk]),
                    {"mode": "apply", "file": upload(suffix, ROW)}, format="multipart")
                kind = CASES[operation]
                assert response_pair(response) == (201 if kind == "enqueue" else 200, None)
                if kind == "preview":
                    assert response.data["valid"] is True
                    assert response.data["rows"][0]["data"]["name"] == ROW["name"]
                    assert domain() == before
                    continue
                if kind == "enqueue":
                    job = BulkImportJob.objects.get(pk=response.data["id"])
                    assert dispatched[-1] == job.pk
                    process_bulk_import_job.run(job.pk)
                    job.refresh_from_db()
                    assert (job.status, job.processed_rows, job.created_count, job.error_count) == ("completed", 1, 1, 0)
                    completed = domain()
                    process_bulk_import_job.run(job.pk)
                    assert domain() == completed
                else:
                    assert (response.data["applied"], response.data["created"], response.data["updated"]) == (True, 1, 0)
                assert list(InventoryProduct.objects.filter(makerspace=space).values_list(
                    "name", "total_quantity", "available_quantity")) == [(ROW["name"], 2, 2)]
                assert list(AuditLog.objects.exclude(pk__in=audit_ids).values_list("action", flat=True)) == ["inventory.bulk_imported"]


@pytest.mark.parametrize("native", [False, True])
def test_every_existing_product_bucket_survives_all_applying_creators(import_world):
    space, _, client, _, _ = import_world
    item = make_product(space, name=ROW["name"], total_quantity=8, available_quantity=2,
                        reserved_quantity=1, issued_quantity=2, damaged_quantity=1, lost_quantity=2)
    saved = {field: getattr(item, field) for field in QUANTITY_BUCKET_FIELDS}
    for operation in operations():
        if CASES[operation] not in {"apply", "enqueue"}:
            continue
        for field in sorted(QUANTITY_BUCKET_FIELDS):
            with rolled_back():
                row = {**ROW, field: 0 if field not in {"total_quantity", "available_quantity"} else 3}
                if field == "available_quantity":
                    row["total_quantity"] = 3
                response = client.post(reverse(operation[0], args=[space.pk]),
                    {"mode": "apply", "rows": [row]}, format="json")
                assert response_pair(response) == (201 if CASES[operation] == "enqueue" else 200, None)
                if CASES[operation] == "enqueue":
                    job = BulkImportJob.objects.get(pk=response.data["id"])
                    process_bulk_import_job.run(job.pk)
                    job.refresh_from_db()
                    assert (job.status, job.created_count, job.updated_count) == ("completed", 0, 1)
                else:
                    assert (response.data["applied"], response.data["created"], response.data["updated"]) == (True, 0, 1)
                item.refresh_from_db()
                assert {key: getattr(item, key) for key in QUANTITY_BUCKET_FIELDS} == saved
                assert InventoryProduct.objects.filter(makerspace=space).count() == 1


@pytest.mark.parametrize("native", [False, True])
def test_every_job_mode_and_status_has_an_exact_claim_and_replay_contract(import_world):
    space, actor, _, _, _ = import_world
    for mode in BulkImportJob.Mode.values:
        for status in BulkImportJob.Status.values:
            with rolled_back():
                job = BulkImportJob.objects.create(makerspace=space, actor=actor, mode=mode, status=status, rows=[ROW])
                before = domain()
                process_bulk_import_job.run(job.pk)
                job.refresh_from_db()
                if status != "pending":
                    assert domain() == before
                else:
                    assert (job.status, job.total_rows, job.processed_rows, job.created_count,
                            job.updated_count, job.error_count, job.error) == ("completed", 1, 1, 1, 0, 0, "")
                    assert job.result["valid"] is True
                    assert InventoryProduct.objects.filter(makerspace=space).count() == int(mode == "apply")
                completed = domain()
                process_bulk_import_job.run(job.pk)
                assert domain() == completed


@pytest.mark.parametrize("native", [False, True])
def test_every_job_mode_malformed_source_fails_once_without_stock_or_audit(import_world):
    space, actor, _, _, _ = import_world
    for mode in BulkImportJob.Mode.values:
        with rolled_back():
            job = BulkImportJob.objects.create(makerspace=space, actor=actor, mode=mode, rows=[])
            audits = list(AuditLog.objects.values())
            process_bulk_import_job.run(job.pk)
            job.refresh_from_db()
            assert (job.status, job.error, job.processed_rows, job.created_count, job.updated_count) == (
                "failed", "Bulk import job has no file or rows.", 0, 0, 0)
            assert InventoryProduct.objects.filter(makerspace=space).count() == 0
            assert list(AuditLog.objects.values()) == audits
            failed = domain()
            process_bulk_import_job.run(job.pk)
            assert domain() == failed

"""Real storage functions, one selected SDK site, four exact failure contracts.

These tests prove the client boundary, not every HTTP caller's rollback. The
separate coverage guard intentionally refuses to equate those two claims.
"""
import hashlib
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.evidence.storage import StorageUnavailable
from apps.hardware_requests.exceptions import workflow_exception_handler
from tests.census.cases_census_D06 import sites_for
from tests.census.faults_census_D06 import FAULTS, sdk_fault
from tests.census.storage_cases_census_D06 import STORAGE_CASES
from tests.census.adapters.d06_runtime import real_evidence_storage

pytestmark = [pytest.mark.area_inventory, pytest.mark.area_lending,
              pytest.mark.area_bookings, pytest.mark.area_machines,
              pytest.mark.area_machine_service, pytest.mark.area_events,
              pytest.mark.area_data_export, pytest.mark.area_tenant_migration,
              pytest.mark.area_backup, pytest.mark.area_membership]


class StorageContractFailure(AssertionError):
    """Only a reached SDK boundary can produce this expected product failure."""


# These boundaries answer a malformed provider reply with the typed storage error. The shared copy came with the
# confirmed D06-28 callers, the others with the storage audit of 18 December.
FIXED_MALFORMED = {
    ("apps/inventory/public_image_storage.py", "copy_object"),
    ("apps/inventory/public_image_storage.py", "object_exists"),
    ("apps/inventory/public_image_storage.py", "put_bytes"),
    ("apps/card_designs/storage.py", "get_bytes"),
    ("apps/card_designs/storage.py", "put_bytes"),
}


def _parameters():
    for site in sites_for("storage_client"):
        for fault in FAULTS:
            marks = ()
            if fault == "malformed" and site.path not in {
                "apps/backup/storage.py", "apps/data_export/storage.py",
                "apps/tenant_migration/object_storage.py",
            } and (site.path, site.owner) not in FIXED_MALFORMED:
                marks = pytest.mark.xfail(strict=True, raises=StorageContractFailure, reason=
                    "CENSUS-D06-6: storage boundary leaks malformed metadata or SDK parser errors")
            yield pytest.param(site, fault, id=f"{site.key}-{fault}", marks=marks)


def _arguments(site, tmp_path):
    key = "evidence/1/issue/census.pdf"
    owner = site.owner
    if owner == "copy_object":
        return ("staging/" + key, key)
    if owner == "copy_from_staging":
        return ("staging/" + key, "private", key)
    if owner in {"digest_object", "object_exists"} and "/tenant_migration/" in site.path:
        return ("private", key)
    if owner in {"upload_archive", "upload_staged", "_upload_archive_bytes"}:
        path = tmp_path / "census.zip"
        path.write_bytes(b"archive")
        return (key, path, "application/zip") if owner == "_upload_archive_bytes" else (key, path)
    if owner in {"put_bytes", "put"}:
        return (key, b"test", "application/pdf")
    if owner == "read":
        return (key, hashlib.sha256(b"test").hexdigest())
    if owner == "stored_pdf":
        return (SimpleNamespace(object_key=key, sha256=hashlib.sha256(b"test").hexdigest()),)
    if owner == "validate_service_object":
        return (SimpleNamespace(object_key=key, original_filename="census.pdf"),
                SimpleNamespace(max_bytes=1024, allowed_extensions=(".pdf",),
                                allowed_mimes=("application/pdf",)))
    return (key,)


def _exception(module, family):
    return {"evidence": StorageUnavailable,
            "export": getattr(module, "ExportStorageError", None),
            "tenant": getattr(module, "TenantObjectStorageError", None),
            "backup": getattr(module, "BackupStorageError", None),
            "print": getattr(module, "PrintStorageUnavailable", None),
            "certificate": getattr(module, "CertificateStorageUnavailable", None)}[family]


@pytest.mark.parametrize("site,fault", list(_parameters()))
def test_storage_client_refuses_failure(site, fault, monkeypatch, tmp_path, real_evidence_storage):
    module = import_module(site.module)
    sdk = Mock()
    sdk.head_object.return_value = {"ContentLength": 4, "ETag": "census"}
    sdk.get_object.return_value = {"Body": Mock(read=Mock(return_value=b"test"))}
    selected = sdk_fault(sdk, site.callee.rsplit(".", 1)[-1], fault)
    if fault == "malformed" and site.owner == "object_exists":
        # Existence consumes HEAD status only; missing ContentLength is not a
        # schema violation here. Inject a genuine malformed wire response.
        from botocore.parsers import ResponseParserError
        selected.side_effect = ResponseParserError("Invalid provider response")
    factory = "client" if "/tenant_migration/" in site.path else (
        "private_client" if "/backup/" in site.path else "_client")
    monkeypatch.setattr(module, factory, lambda *args, **kwargs: sdk)
    # Finalize's ancillary HEAD is not the selected failure. It succeeds without
    # promotion; no object-writing or cleanup function is mocked wholesale.
    if site.owner == "validated_photo":
        monkeypatch.setattr(module.shared, "_client", lambda: sdk)
    result, error = None, None
    try:
        result = getattr(module, site.owner)(*_arguments(site, tmp_path))
    except Exception as exc:
        error = exc
    selected.assert_called_once()  # Harness/precondition failure must never xfail.
    family = STORAGE_CASES[(site.path, site.owner)]
    expected = _exception(module, family)
    if type(error) is not expected:
        raise StorageContractFailure(
            f"{site.key}: expected {expected.__name__}, got {type(error).__name__}, result={result!r}")
    if family == "evidence":
        response = workflow_exception_handler(error, {})
        assert (response.status_code, response.data) == (503, {
            "detail": "Evidence storage is unavailable.", "code": "evidence_storage_unavailable"})
    if family == "print":
        assert (error.status_code, error.get_codes()) == (503, {
            "print": "print_storage_unavailable", "certificate": "certificate_storage_unavailable"}[family])
    # A failed read/head must not start promoting or deleting any provider object.
    if site.callee.endswith((".get_object", ".head_object")):
        assert (sdk.put_object.call_count, sdk.copy_object.call_count,
                sdk.delete_object.call_count, sdk.delete_objects.call_count) == (0, 0, 0, 0)

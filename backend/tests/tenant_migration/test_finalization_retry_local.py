"""Which failures keep a committed import resumable, without a database."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock
import uuid

import pytest
from botocore.exceptions import ClientError, ConnectTimeoutError, EndpointConnectionError, NoCredentialsError
from django.db import IntegrityError, OperationalError
from django.utils import timezone

from apps.tenant_migration import finalization_retry, materialization_failure, object_promotion
from apps.tenant_migration.finalization_retry import ImportFinalizationDeferred, is_transient, resumable_finalization
from apps.tenant_migration.insertion_errors import ImportVerificationError
from apps.tenant_migration.models_import_objects import TenantImportObject
from apps.tenant_migration.object_storage import TenantObjectStorageError


def _storage(cause):
    error = TenantObjectStorageError("storage")
    error.__cause__ = cause
    return error


def _client(status, code="Other"):
    return ClientError({"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": status}}, "CopyObject")


@pytest.mark.parametrize("error", [
    _storage(_client(503)), _storage(_client(429)), _storage(_client(400, "RequestTimeout")),
    _storage(EndpointConnectionError(endpoint_url="http://minio")), _storage(ConnectTimeoutError(endpoint_url="x")),
    _storage(ConnectionResetError()), OperationalError("server closed the connection"),
])
def test_a_passing_problem_is_transient(error):
    assert is_transient(error)


@pytest.mark.parametrize("error", [
    _storage(_client(404, "NoSuchKey")), _storage(_client(403, "AccessDenied")), _storage(NoCredentialsError()),
    _storage(PermissionError()), _storage(None), ImportVerificationError("checksum"), IntegrityError("duplicate"),
    ValueError("bug"),
])
def test_everything_else_fails_at_once(error):
    assert not is_transient(error)


def _run(error):
    with resumable_finalization(uuid.uuid4()):
        raise error


def test_attempts_are_spent_only_on_transient_errors_and_run_out(monkeypatch):
    count = Mock(return_value=True)
    monkeypatch.setattr(finalization_retry, "_count_attempt", count)
    with pytest.raises(ImportFinalizationDeferred):
        _run(_storage(_client(503)))
    with pytest.raises(ImportVerificationError):
        _run(ImportVerificationError("checksum"))
    assert count.call_count == 1
    count.return_value = False
    with pytest.raises(TenantObjectStorageError):
        _run(_storage(_client(503)))


def test_a_deferred_import_is_neither_failed_nor_cleaned(monkeypatch):
    rollback, jobs = Mock(), Mock()
    monkeypatch.setattr(materialization_failure, "rollback_import_objects", rollback)
    monkeypatch.setattr(materialization_failure, "TenantImportJob", jobs)
    materialization_failure.handle_materialization_failure(
        job=SimpleNamespace(pk=1), target=None, error=ImportFinalizationDeferred("later"))
    rollback.assert_not_called()
    assert not jobs.mock_calls


@pytest.mark.parametrize("error,cleaned", [(_storage(_client(503)), 0), (_storage(_client(403)), 1)])
def test_a_transient_copy_error_keeps_the_claimed_file(monkeypatch, error, cleaned):
    row = SimpleNamespace(pk=1, state=TenantImportObject.State.STAGED, staging_key="s", bucket_kind="private",
                          target_key="t", content_type="")
    objects = Mock()
    objects.get.return_value = row
    monkeypatch.setattr(object_promotion, "TenantImportObject",
                        SimpleNamespace(objects=objects, State=TenantImportObject.State))
    now = timezone.now() + timedelta(0)
    monkeypatch.setattr(object_promotion, "_claim_staged_object", lambda _row: now)
    monkeypatch.setattr(object_promotion.object_storage, "copy_from_staging", Mock(side_effect=error))
    clean = Mock()
    monkeypatch.setattr(object_promotion, "_clean_failed_promotion", clean)
    job = Mock()
    job.import_objects.order_by.return_value.values_list.return_value = [1]
    with pytest.raises(TenantObjectStorageError):
        object_promotion.promote_import_objects(job)
    assert clean.call_count == cleaned

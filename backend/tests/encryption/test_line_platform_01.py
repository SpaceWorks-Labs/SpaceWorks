from io import StringIO
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection
from django.db.models import QuerySet
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.accounts.models import User
from apps.encryption import account_services, events_admission_rows, key_notifications, readiness, rekey_tasks
from apps.encryption.admin_search import ScopedPiiAdminSearchMixin
from apps.encryption.brokers.aws_kms import AwsKmsBroker
from apps.encryption.models_rotation import KeyRotationJob, MakerspaceSearchKey
from apps.encryption.rekey_finish import fail
from apps.encryption.rotation import start_search_key_rotation
from apps.hardware_requests.models import HardwareRequest
from apps.notifications.models import Notification
from tests.encryption.conftest import enabled_encryption
from tests.encryption.test_key_rotation import _space_with_requests, _superadmin
from tests.r2_superadmin_local.helpers import api


@pytest.mark.parametrize("enabled,expected", [
    (False, ("title", "name", "person__name")),
    (True, ("title",)),
])
def test_admin_search_keeps_the_shared_fields_untouched(settings, enabled, expected):
    settings.PII_ENCRYPTION_ENABLED = enabled

    class Parent:
        search_fields = ("title", "name")

        def get_search_fields(self, request):
            return self.search_fields

        def get_search_results(self, request, queryset, term):
            assert self.search_fields == Parent.search_fields
            assert self.get_search_fields(request) == expected
            return queryset, False

    class SearchAdmin(ScopedPiiAdminSearchMixin, Parent):
        pii_search_fields = ("name",)
        pii_search_relation = "person__"

    rows = object()
    assert SearchAdmin().get_search_results(None, rows, "Ada") == (rows, False)


def test_tenant_kms_has_explicit_timeout_and_retry_bounds(monkeypatch, settings):
    settings.PII_AWS_KMS_KEY_ID = "test-key"
    settings.PII_AWS_KMS_REGION = "us-east-1"
    settings.PII_AWS_KMS_ENDPOINT_URL = ""
    client = Mock()
    monkeypatch.setattr("boto3.client", client)
    AwsKmsBroker()._client()
    assert client.call_args.args == ("kms",)
    config = client.call_args.kwargs["config"]
    assert (config.connect_timeout, config.read_timeout, config.retries) == (2, 5, {"total_max_attempts": 2})


@pytest.mark.django_db
def test_notice_write_failure_still_attempts_email(monkeypatch):
    job = SimpleNamespace(pk=5, makerspace=None, status="running")
    monkeypatch.setattr(key_notifications, "content", lambda _: {"subject": "test", "text": "test", "link": "/"})
    monkeypatch.setattr(Notification.objects, "create", Mock(side_effect=IntegrityError("test")))
    email = Mock()
    monkeypatch.setattr(key_notifications, "_email", email)
    key_notifications.notify(job)
    email.assert_called_once_with(job)


def test_envelope_admission_reuses_model_metadata(monkeypatch):
    monkeypatch.setattr(events_admission_rows, "strict_active", lambda: True)
    monkeypatch.setattr(events_admission_rows, "require_grant", Mock())
    get_models = Mock(return_value=[User])
    monkeypatch.setattr(events_admission_rows.apps, "get_models", get_models)
    cache = getattr(events_admission_rows, "_models_by_table", None)
    if cache:
        cache.cache_clear()
    try:
        for _ in range(2):
            events_admission_rows.require_envelope(tenant_id=3, table=User._meta.db_table, pk=5)
        get_models.assert_called_once_with()
    finally:
        if cache:
            cache.cache_clear()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("has_fence", [False, True])
def test_rotate_account_without_live_key_returns_typed_refusal(settings, has_fence):
    settings.ACCOUNT_SAVED_DETAILS_ENABLED = True
    settings.ACCOUNT_PII_KEY_BROKER = "local"
    from cryptography.fernet import Fernet

    settings.ACCOUNT_PII_MASTER_KEY = Fernet.generate_key().decode()
    owner = User.objects.create_user(username="line-platform-no-key")
    if has_fence:
        account_services.PiiAccountWriteFence.objects.create(user=owner)
    with pytest.raises(account_services.AccountKeyUnavailable, match=r"^Account key unavailable\.$") as error:
        account_services.rotate_account_key(owner.pk, owner)
    assert (error.value.status_code, error.value.code) == (503, "account_key_unavailable")


@pytest.mark.django_db
def test_api_restarts_failed_search_rotation_with_same_building_key():
    with enabled_encryption():
        space, _ = _space_with_requests(1)
        actor = _superadmin()
        failed = start_search_key_rotation(actor, space)
        fail(failed)
        response = api(actor).post(
            reverse("admin-platform-space-key-rotate", kwargs={"makerspace_id": space.pk}),
            {"action": "rotate_search_key", "confirm_slug": space.slug}, format="json",
        )
        assert response.status_code == 202, response.data
        running = KeyRotationJob.objects.get(makerspace=space, status="running")
        assert running.pk != failed.pk and running.to_version == failed.to_version
        assert running.from_version == failed.from_version
        assert list(MakerspaceSearchKey.objects.filter(makerspace=space).values_list("version", "status")) == [
            (failed.to_version, "building"),
        ]


@pytest.mark.django_db
def test_strict_readiness_query_count_does_not_grow_per_encrypted_row(monkeypatch):
    from apps.encryption.registry import field_for

    with enabled_encryption():
        space, (first,) = _space_with_requests(1)
        field = field_for(first, "requester_name")
        monkeypatch.setattr(readiness, "all_fields", lambda: (field,))
        monkeypatch.setattr(readiness, "unwrap_dek", Mock())
        with CaptureQueriesContext(connection) as one_row:
            readiness.assert_ready(strict=True)
        for index in range(30):
            HardwareRequest.objects.create(
                makerspace=space, requester=first.requester, requester_username="test", requester_name=f"Person {index}",
            )
        with CaptureQueriesContext(connection) as many_rows:
            readiness.assert_ready(strict=True)
        assert len(many_rows) == len(one_row)


@pytest.mark.django_db
def test_key_job_counts_consecutive_chunk_failures(monkeypatch):
    with enabled_encryption():
        space, _ = _space_with_requests(6)
        job = start_search_key_rotation(_superadmin(), space)
        reindex = rekey_tasks.reindex_rows
        monkeypatch.setattr(rekey_tasks, "labels_for", lambda _: ["hardware_requests.HardwareRequest"])
        work = Mock()
        monkeypatch.setattr(rekey_tasks, "reindex_rows", work)
        for _ in range(rekey_tasks.MAX_ATTEMPTS):
            work.side_effect = RuntimeError("temporary")
            assert rekey_tasks.advance_running(budget=1) == 1
            job.refresh_from_db()
            assert job.attempts == 1
            work.side_effect = reindex
            assert rekey_tasks.advance_running(budget=1) == 1
            job.refresh_from_db()
            assert job.status == "running" and job.attempts == 0


@pytest.mark.django_db
@pytest.mark.parametrize("command", ["backfill_scoped_pii", "decrypt_scoped_pii", "reindex_scoped_pii"])
def test_maintenance_advances_over_rows_vanished_after_id_scan(monkeypatch, settings, command):
    settings.PII_ENCRYPTION_ENABLED = False
    space, (row,) = _space_with_requests(1)
    actor = _superadmin()
    original = QuerySet.select_for_update

    def vanished(self, *args, **kwargs):
        locked = original(self, *args, **kwargs)
        return locked.none() if self.model is HardwareRequest else locked

    monkeypatch.setattr(QuerySet, "select_for_update", vanished)
    options = {"actor_id": actor.pk} if command == "decrypt_scoped_pii" else {}
    output = StringIO()
    call_command(command, makerspace=space.pk, model=row._meta.label, dry_run=True, stdout=output, **options)
    assert f"checkpoint={row.pk}" in output.getvalue()
    if command == "reindex_scoped_pii":
        assert output.getvalue().splitlines()[-1] == "rows=0 problems=n/a"


@pytest.mark.django_db
def test_fence_commands_expose_the_safe_refusal_reason():
    actor = _superadmin()
    space, _ = _space_with_requests(0)
    options = {"makerspace": space.pk, "operation_kind": "search_rotation", "actor_id": actor.pk}
    call_command("close_pii_write_fence", stdout=StringIO(), **options)
    with pytest.raises(CommandError) as closed:
        call_command("close_pii_write_fence", **options)
    assert str(closed.value) == "PII write fence is already closed."
    with pytest.raises(CommandError) as unknown:
        call_command("open_pii_write_fence", operation=str(uuid4()), actor_id=actor.pk)
    assert str(unknown.value) == "No closed PII write fence matches this operation."


@pytest.mark.django_db
def test_reindex_verification_requires_enabled_encryption(settings):
    settings.PII_ENCRYPTION_ENABLED = False
    with pytest.raises(CommandError) as error:
        call_command("reindex_scoped_pii", makerspace=1, model=HardwareRequest._meta.label, verify_only=True)
    assert str(error.value) == "PII_ENCRYPTION_ENABLED must be enabled to verify search indexes."

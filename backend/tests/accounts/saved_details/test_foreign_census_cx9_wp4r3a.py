"""Every addressed saved asset/export/intent method conceals another account's row."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import User
from apps.accounts.saved_details.models import (
    AccountSavedDetailsExportJob, MemberSavedAsset, SavedDetailUpdateIntent,
)
from apps.encryption.account_services import prepare_account_key
from apps.encryption.account_write_fence import account_write
from tests.accounts.saved_details.test_route_census_cx9_wp4r3a import operations, snapshot
from tests.modules.test_switch_matrix_objects_rest_support import _no_write

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_auth,
              pytest.mark.area_member_accounts, pytest.mark.area_tenancy]


def test_every_addressed_provider_method_has_identical_foreign_and_missing_refusals(owner):
    other = User.objects.create_user(username="vault-r3a-foreign")
    prepare_account_key(owner.pk)
    key = prepare_account_key(other.pk)
    asset = MemberSavedAsset.objects.create(user=other, object_key="r3a-foreign-final",
        staging_key="r3a-foreign-stage", verification_key="r3a-foreign-verify", size_bytes=10)
    export = AccountSavedDetailsExportJob.objects.create(user=other, state="expired",
        object_key="r3a-foreign-export", expires_at=timezone.now() - timedelta(seconds=1))
    # A cleaned terminal intent retains its locator without needing synthetic event rows.
    with account_write(other.pk):
        intent = SavedDetailUpdateIntent.objects.create(id=uuid4(), user=other, operation_uuid=uuid4(),
            event_id=1, subject_kind="registration", subject_id=1, key_version=key.version,
            key_epoch=key.epoch, state="failed", encrypted_payload="",
            expires_at=timezone.now() + timedelta(hours=1))
    locators = {"asset_id": (asset.pk, asset.pk + 1000),
                "job_uuid": (export.job_uuid, uuid4()),
                "operation_uuid": (intent.operation_uuid, uuid4())}
    cases = [(row, method) for row, method in operations()
             if set(row.pattern.pattern.converters) - {"field_key"}]
    assert {name for row, _ in cases for name in row.pattern.pattern.converters} == set(locators), (
        "a new addressed operation needs a real foreign-row fixture")
    before, visited = snapshot(), set()
    factory = APIRequestFactory()
    for row, method in cases:
        name, = row.pattern.pattern.converters
        responses = []
        operation = uuid4()
        for locator in locators[name]:
            cache.clear()
            body = {"operation_id": str(operation), "expected_version": 1, "generation": 1}
            if method == "DELETE":
                body.pop("generation")
            request = factory.generic(method, "/api/v1/member/saved-details/", b"{}",
                                      content_type="application/json")
            if method in {"POST", "DELETE"}:
                request = getattr(factory, method.lower())("/api/v1/member/saved-details/", body,
                    format="json", HTTP_IDEMPOTENCY_KEY=str(operation))
            force_authenticate(request, user=owner)
            with connection.execute_wrapper(_no_write):
                response = row.callback(request, **{name: locator})
            assert (response.status_code, str(response.data["code"])) == (404, "not_found"), (
                row.view_name, method, response.data)
            assert response["Cache-Control"] == "private, no-store"
            responses.append(response.data)
        assert responses[0] == responses[1], (row.view_name, method)
        visited.add((row.view_name, method))
    assert visited == {(row.view_name, method) for row, method in cases}
    assert snapshot() == before

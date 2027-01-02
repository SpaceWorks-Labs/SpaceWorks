"""FLOW-PLATFORM: the platform key routes edited in every job state (decision 1123).

Key job: none running / running / finished. Each refusal must start no job and write no audit row.
"""
import uuid

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.encryption.models import KeyRotationJob
from apps.encryption.rekey_tasks import advance_running
from tests.encryption.conftest import enabled_encryption
from tests.r2_superadmin_local.helpers import api, space, superadmin

pytestmark = pytest.mark.django_db
PLATFORM = "/api/v1/admin/platform/spaces"


def _rotate(client, lab, action="rotate_dek", slug=None):
    return client.post(f"{PLATFORM}/{lab.pk}/keys/rotate", {"action": action, "confirm_slug": slug or lab.slug},
                       format="json")


def _finish():
    for _ in range(20):
        if not advance_running():
            return
    raise AssertionError("key job did not finish")


def test_a_rotation_starts_once_is_refused_while_running_and_allowed_again_after_it_finishes():
    with enabled_encryption():
        from tests.encryption.test_key_rotation import _space_with_requests

        lab, _rows = _space_with_requests(1)  # a space only has a key once it has stored something encrypted
        client = api(superadmin())
        first = _rotate(client, lab)
        assert first.status_code == 202
        assert KeyRotationJob.objects.filter(makerspace=lab, status="running").count() == 1
        before = AuditLog.objects.count()
        second = _rotate(client, lab)
        assert second.status_code == 409 and second.json()["code"] == "key_action_refused"
        assert KeyRotationJob.objects.filter(makerspace=lab).count() == 1 and AuditLog.objects.count() == before
        _finish()
        assert not KeyRotationJob.objects.filter(makerspace=lab, status="running").exists()
        assert _rotate(client, lab).status_code == 202
        assert KeyRotationJob.objects.filter(makerspace=lab).count() == 2


def test_a_rotation_without_encryption_is_refused_and_starts_nothing():
    with override_settings(PII_ENCRYPTION_ENABLED=False):
        lab = space("keys-disabled")
        response = _rotate(api(superadmin()), lab)
        assert response.status_code == 409 and not KeyRotationJob.objects.exists()


def test_the_slug_must_be_typed_back_and_the_action_must_be_known():
    with enabled_encryption():
        lab = space("keys-typed")
        client = api(superadmin())
        assert _rotate(client, lab, slug="not-the-slug").status_code == 400
        assert _rotate(client, lab, action="burn_it_down").status_code == 400
        assert not KeyRotationJob.objects.exists()


def test_an_unknown_space_is_a_404_and_a_stale_login_is_refused():
    with enabled_encryption():
        lab = space("keys-gone")
        assert api(superadmin()).post(f"{PLATFORM}/999999/keys/rotate",
                                      {"action": "rotate_dek", "confirm_slug": "x"}, format="json"
                                      ).status_code == 404
        stale = APIClient(HTTP_HOST="localhost")
        stale.force_authenticate(superadmin("keys-stale-root"))  # no recorded re-authentication
        refused = _rotate(stale, lab)
        assert (refused.status_code, refused.json()["code"]) == (403, "permission_denied")  # stale re-auth: 403
        assert not KeyRotationJob.objects.exists()


def test_an_archive_key_job_is_refused_for_an_archive_that_is_not_this_spaces_stale_one():
    lab, other = space("keys-arch"), space("keys-arch-other")
    client = api(superadmin())
    url = f"{PLATFORM}/{lab.pk}/keys/archives/{uuid.uuid4()}"
    refused = client.post(url, {"action": "purge", "confirm_slug": lab.slug}, format="json")
    assert refused.status_code == 409 and refused.json()["code"] == "archive_not_stale"
    assert client.post(url, {"action": "purge", "confirm_slug": other.slug}, format="json").status_code == 400
    assert client.post(url, {"action": "shred", "confirm_slug": lab.slug}, format="json").status_code == 400
    assert not AuditLog.objects.filter(action="backup.archive_key_job_queued").exists()

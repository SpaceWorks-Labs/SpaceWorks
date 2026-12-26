"""backend-B22-r2 F1: the server stays ready after a normal key rotation (PostgreSQL)."""

import pytest
from django.db import connection
from rest_framework.test import APIClient

from apps.encryption.cache import dek_cache
from apps.encryption.crypto import PiiUnavailable
from apps.encryption.models import MakerspaceEncryptionKey
from apps.encryption.readiness import assert_ready
from apps.encryption.rotation import start_dek_rotation
from apps.operations import views_health
from tests.encryption.conftest import enabled_encryption
from tests.encryption.test_key_rotation import _run_to_completion, _space_with_requests, _superadmin

pytestmark = pytest.mark.django_db


def test_a_finished_rotation_leaves_the_server_ready(monkeypatch):
    monkeypatch.setattr(views_health, "_encryption_ready_until", 0.0)
    # The test host has no host marker; this test is about the keys, not the marker.
    monkeypatch.setattr("apps.backup.host_readiness.assert_host_ready", lambda _path: None)
    with enabled_encryption():
        space, _rows = _space_with_requests()
        start_dek_rotation(_superadmin(), space)
        _run_to_completion()
        assert MakerspaceEncryptionKey.objects.get(makerspace=space, version=1).status == "disabled"
        dek_cache.clear()
        assert_ready()
        assert_ready(strict=True)
        assert APIClient().get("/api/v1/health/readiness/").status_code == 200


def test_a_value_still_naming_a_retired_version_is_not_ready():
    with enabled_encryption():
        space, rows = _space_with_requests()
        with connection.cursor() as cursor:
            cursor.execute("SELECT requester_name FROM hardware_requests_hardwarerequest WHERE id = %s", [rows[0].pk])
            old_envelope = cursor.fetchone()[0]
        start_dek_rotation(_superadmin(), space)
        _run_to_completion()
        with connection.cursor() as cursor:
            cursor.execute("UPDATE hardware_requests_hardwarerequest SET requester_name = %s WHERE id = %s",
                           [old_envelope, rows[0].pk])
        dek_cache.clear()
        with pytest.raises(PiiUnavailable):
            assert_ready()

"""MACH-FINISH: artifact complete against a REAL reserved upload (only the storage SDK is doubled)."""
import pytest

from apps.audit.models import AuditLog
from tests.devices.adapter_named_mfin import call
from tests.devices.test_artifact_reserved_signer_wp_prodfix1 import real_artifact

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_devices]


def test_artifact_complete_promotes_a_real_pending_artifact_once_and_a_repeat_is_idempotent(settings, monkeypatch):
    case, _, _, row, _debt, _provider, _, _ = real_artifact(settings, monkeypatch, ready=False)
    done = call(case, "devices:device-adapter-artifact-complete", [row.pk])
    assert (done.status_code, done.data) == (200, {"artifact_id": str(row.pk), "status": "ready"}), done.data
    again = call(case, "devices:device-adapter-artifact-complete", [row.pk])
    assert (again.status_code, again.data["status"]) == (200, "ready")
    stored = AuditLog.objects.get(action="devices.adapter_artifact_stored")  # the repeat adds none
    assert stored.actor_id is None and stored.meta["artifact_id"] == str(row.pk)
    row.refresh_from_db()
    assert row.status == "ready"

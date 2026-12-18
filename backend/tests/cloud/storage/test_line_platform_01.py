import json
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.storage_capabilities import operation_probes, probes, runtime, upload_probes, verification
from apps.storage_capabilities.contracts import CapabilityError
from apps.storage_capabilities.presigning import presign_upload
from tests.cloud.storage.test_contracts import configuration, contract


@pytest.mark.django_db(transaction=True)
def test_lock_proof_is_reused_until_retention_changes_or_proof_ages(settings, monkeypatch):
    settings.SPACEWORKS_DEPLOYMENT_MODE = "host"
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    settings.STORAGE_CAPABILITIES_FILE = ""
    value = contract(versioning="enabled", list_delete_versions=True, object_lock=True,
                     conditional_create=False, copy=False)
    now = timezone.now().replace(microsecond=0)
    clock = [now]
    monkeypatch.setattr(timezone, "now", lambda: clock[0])
    monkeypatch.setattr(probes, "inspect_bucket", lambda *args: {
        "versioning": "enabled", "object_lock_configured": True,
    })
    monkeypatch.setattr(upload_probes, "probe_upload_methods", lambda *args: {})
    client = Mock(meta=SimpleNamespace(endpoint_url=value.identity.endpoint, region_name=value.identity.region))
    client.put_object.return_value = {"VersionId": "locked-version"}
    client.get_object_retention.side_effect = lambda **kwargs: {"Retention": {
        "Mode": client.put_object.call_args.kwargs["ObjectLockMode"],
        "RetainUntilDate": client.put_object.call_args.kwargs["ObjectLockRetainUntilDate"],
    }}
    client.delete_object.side_effect = ClientError({"Error": {"Code": "AccessDenied"}}, "DeleteObject")

    def qualify(retention=30 * 86400, **kwargs):
        return verification.verify_and_save(client, value, object_lock_mode="COMPLIANCE",
                                            object_lock_retention_seconds=retention, **kwargs)

    first = qualify()
    clock[0] += timedelta(minutes=5)
    assert qualify() == first
    assert client.put_object.call_count == 1
    assert verification.verified_state(value).facts == first
    actions = ["storage.object_lock_probe_requested", "storage.capabilities_verified"]
    assert list(AuditLog.objects.filter(action__in=actions).order_by("pk").values_list("action", flat=True)) == actions

    changed_retention = 31 * 86400
    changed = qualify(changed_retention)
    assert changed["lock_probe_key"] != first["lock_probe_key"]
    assert changed["lock_probe_retention_seconds"] == changed_retention
    assert client.put_object.call_count == 2
    clock[0] += timedelta(days=7)
    assert qualify(changed_retention)["lock_probe_key"] != changed["lock_probe_key"]
    assert client.put_object.call_count == 3
    qualify(changed_retention, force_object_lock_probe=True)
    assert client.put_object.call_count == 4


@pytest.mark.parametrize("code", ["storage_budget_exhausted", "storage_attempt_fenced"])
def test_lock_probe_preserves_budget_and_attempt_refusals(monkeypatch, code):
    monkeypatch.setattr("apps.audit.services.record", Mock())
    monkeypatch.setattr(operation_probes, "checkpoint", Mock(side_effect=CapabilityError(code)))
    client = Mock()
    with pytest.raises(CapabilityError) as error:
        operation_probes.probe_object_lock(
            client, contract(versioning="enabled", list_delete_versions=True, object_lock=True), mode="COMPLIANCE",
        )
    assert error.value.code == code
    client.put_object.assert_not_called()


def test_presign_parses_once_and_reuses_verified_state(settings, monkeypatch, tmp_path):
    settings.SPACEWORKS_DEPLOYMENT_MODE = "host"
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    path = tmp_path / "capabilities.json"
    source = configuration()
    path.write_text(json.dumps(source), encoding="utf-8")
    settings.STORAGE_CAPABILITIES_FILE = str(path)
    parse = Mock(wraps=runtime.read_configuration)
    monkeypatch.setattr(runtime, "read_configuration", parse)
    original_binding = verification._binding_role
    def verified(contract):
        assert original_binding(contract) == "private"
        return SimpleNamespace(facts={"presign_methods": ["put"]})

    verify = Mock(side_effect=verified)
    monkeypatch.setattr(verification, "verified_state", verify)
    client = Mock(meta=SimpleNamespace(endpoint_url="https://s3.example.test", region_name="auto"))
    client.generate_presigned_url.return_value = "https://s3.example.test/signed"
    signed = presign_upload(client, backend_client=client, bucket="private", key="staging/probe",
                            content_type="image/png", max_bytes=8, exact_bytes=8, ttl=60, requested="put")
    assert signed["method"] == "PUT"
    assert parse.call_count == verify.call_count == 1
    source["buckets"]["private"]["generation"] = 12
    path.write_text(json.dumps(source), encoding="utf-8")
    assert runtime.configured_contracts()["private"].generation == 12
    assert parse.call_count == 2

from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError

from apps.audit import anchors_object_storage
from apps.storage_capabilities import delivery_probes, operation_probes, upload_probes
from apps.storage_capabilities.contracts import CapabilityError
from tests.cloud.storage.test_contracts import contract
from tests.cloud.storage.test_delivery_probes import setup as delivery_options


@pytest.mark.parametrize("module, primary_code", [
    (delivery_probes, "storage_signed_download_unproven"),
    (upload_probes, "storage_post_upload_unproven"),
    (operation_probes, "storage_operation_probe_unknown"),
])
def test_probe_cleanup_failure_logs_safe_primary_code(monkeypatch, caplog, module, primary_code):
    monkeypatch.setattr(module, "checkpoint", lambda: None)
    client = Mock()
    if module is delivery_probes:
        options = delivery_options(monkeypatch)
        monkeypatch.setattr(module, "_http", Mock(return_value=(403, b"", {})))
        probe = lambda: module.probe_delivery(**options)
    elif module is upload_probes:
        monkeypatch.setattr("apps.backup.managed.presigns.register_presign", lambda expiry: None)
        monkeypatch.setattr(module, "_post", Mock(return_value=403))
        probe = lambda: module.probe_upload_methods(client, contract(presign_methods={"post"}))
    else:
        client.put_object.side_effect = OSError("raw provider response with secrets")
        probe = lambda: module.probe_object_operations(client, contract())
    cleanup = Mock(side_effect=ClientError({"Error": {
        "Code": "AccessDenied", "Message": "raw cleanup response with secrets",
    }}, "DeleteObject"))
    monkeypatch.setattr(module, "delete_exact_key", cleanup)

    with pytest.raises(CapabilityError) as refusal:
        probe()

    assert refusal.value.code == "storage_probe_cleanup_failed"
    assert cleanup.call_count == (1 if module is upload_probes else 2)
    records = [record for record in caplog.records if record.name == module.__name__]
    assert [(record.message, record.primary_error_code, record.exc_info) for record in records] == [
        ("storage_probe_cleanup_failed", primary_code, None),
    ]
    assert "response with secrets" not in caplog.text


def test_object_anchor_module_exposes_its_protocol_docstring():
    assert anchors_object_storage.__doc__.startswith("Object-storage collector protocol")

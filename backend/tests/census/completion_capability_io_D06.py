"""Capability-backed deletion, promotion, usage and upload/delivery recipes."""
from io import BytesIO
from types import SimpleNamespace as NS
from unittest.mock import Mock

from apps.backup import storage as backup
from apps.evidence import storage as evidence
from apps.storage_capabilities import CapabilityError
from tests.census.completion_faults_D06 import unavailable
from tests.census.completion_probe_store_D06 import ProbeStore
from tests.census.completion_storage_contract_D06 import install
from tests.census.faults_census_D06 import Reply

OWNERS = {
    "apps/storage_capabilities/accounting.py": ("usage_page",),
    "apps/storage_capabilities/deletion.py": ("assert_head_absent", "delete_exact_key", "delete_owned_prefix", "version_pages"),
    "apps/storage_capabilities/delivery_probes.py": ("probe_delivery",),
    "apps/storage_capabilities/promotion.py": ("promote",),
    "apps/storage_capabilities/upload_probes.py": ("_assert_content",),
    "apps/operations/cloud_quotas/sampling.py": ("_multipart",),
}


def prepare(site, injected, monkeypatch, settings, tmp_path):
    from importlib import import_module
    module = import_module(site.module)
    sdk, key = injected.sdk, "census/object"
    expected, code, value = evidence.StorageUnavailable, None, None
    settings.SPACEWORKS_DEPLOYMENT_MODE, settings.SPACEWORKS_DEPLOYMENT_PROFILE = "host", "full"
    settings.STORAGE_CAPABILITIES_FILE = ""
    monkeypatch.setattr(evidence, "_client", lambda *a, **kw: sdk)
    monkeypatch.setattr(backup, "client", lambda **kw: sdk)
    if site.owner == "_multipart":
        contracts = install(tmp_path, settings, sdk)
        expected = type(injected.error)
        call = lambda: module._multipart(sdk, contracts["private"], {"phase": "multipart"})
    elif site.owner == "usage_page":
        install(tmp_path, settings, sdk, versioned=site.callee.endswith("list_object_versions"))
        expected, code = CapabilityError, "storage_usage_unknown"
        call = lambda: module.usage_page(sdk, bucket="private")
    elif site.path.endswith("deletion.py"):
        versioned = site.callee.endswith(("delete_objects", "list_object_versions"))
        install(tmp_path, settings, sdk, versioned=versioned)
        injected.overrides["list_object_versions"] = lambda **kw: {
            "Versions": [{"Key": key, "VersionId": "v1", "Size": 4}]}
        if site.owner == "delete_owned_prefix":
            expected, value = None, False
            injected.overrides["list_objects_v2"] = lambda **kw: {}
            call = lambda: backup.delete_archive_prefix("census/")
        else:
            call = lambda: evidence.delete_object_strict(key)
    elif site.owner == "promote":
        from apps import private_uploads
        # Pre-existing final absence is established through the real reader.
        original = injected._method("head_object")
        def head(**kwargs):
            if kwargs["Key"] == key:
                raise unavailable("NoSuchKey", 404)
            return original(**kwargs)
        sdk.head_object.side_effect = head
        call = lambda: private_uploads.finalize(evidence, key, 1024)
    elif site.owner == "probe_delivery":
        contracts = install(tmp_path, settings, sdk)
        store = ProbeStore(injected, contracts["private"])
        sdk.generate_presigned_url.return_value = "https://provider.invalid/blob?signed=yes"
        def http(request, **kwargs):
            reply = Reply("success", body=module.PROBE_IMAGE)
            reply.status = 200 if "?signed=" in request.full_url else 403
            return reply
        monkeypatch.setattr(module, "urlopen", http)
        expected, code = CapabilityError, "storage_delivery_probe_unknown"
        call = lambda: module.probe_delivery(private_client=sdk, public_client=sdk, signing_client=sdk,
            private_contract=contracts["private"], public_contract=contracts["public_image"],
            public_base_url="https://images.example.test", frontend_origins=["https://space.example.test"])
    else:
        from tests.cloud.storage.test_contracts import contract
        value_contract = contract()
        store = ProbeStore(injected, value_contract)
        sdk.generate_presigned_url.return_value = "https://provider.invalid/put"
        def http(request, **kwargs):
            reply = Reply("success", body=b"")
            reply.status = 403 if request.get_header("Content-type") == "application/pdf" else 200
            if reply.status == 200:
                # The signed PUT succeeded at the fake provider. Cleanup must
                # remove that precise object even when readback fails later.
                # Recover the key from the local signer invocation.
                object_key = sdk.generate_presigned_url.call_args.kwargs["Params"]["Key"]
                store.objects[object_key] = {"data": request.data}
            return reply
        monkeypatch.setattr(module, "urlopen", http)
        expected, code = CapabilityError, "storage_upload_probe_unknown"
        call = lambda: module.probe_upload_methods(sdk, value_contract)
    return call, expected, code, value

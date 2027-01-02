"""Explicit invocation recipes for staged forms, submissions and finance objects."""
from datetime import timedelta
from hashlib import sha256
from types import SimpleNamespace as NS
from unittest.mock import Mock

from django.utils import timezone

from apps.makerspaces.private_upload_transport import (
    ByteRange, ObjectLocator, PrivateTransportError, stream_private,
)
from tests.census.completion_faults_D06 import unavailable

KEY = "events/1/assets/census.pdf"

# Registration is per lexical owner; completion_bindings freezes the exact sites.
OWNERS = {
    "apps/events/staged_forms/storage.py": (
        "StageStorage.read_uploaded", "StageStorage.promote_bytes", "StageStorage.read_range"),
    "apps/events/submissions/storage.py": (
        "EventAssetStorage.initialize", "EventAssetStorage.head", "EventAssetStorage.complete",
        "EventAssetStorage.freeze"),
    "apps/events/submissions/storage_cleanup.py": ("delete_keys",),
    "apps/events/submissions/storage_promotion.py": ("existing", "promote"),
    "apps/payments/event_payouts/attachment_storage.py": (
        "FinanceStorage.head", "FinanceStorage.read", "FinanceStorage.promote", "FinanceStorage.reader"),
    "apps/events/contracts/asset_registration.py": ("read_range",),
    "apps/maker_formats/range_reader.py": ("S3RangeReader.read",),
}


def streamed(reader):
    now = timezone.now()
    return list(stream_private(locator=ObjectLocator(bucket="private", key=KEY),
        byte_range=ByteRange(0, 3, 4, False), reader=reader, authorize=lambda: None,
        clock=lambda: now, not_after=now + timedelta(minutes=1)))


def prepare(site, fault, monkeypatch):
    from importlib import import_module
    module = import_module(site.module)
    sdk = fault.sdk
    asset = NS(staging_key="staging/" + KEY, object_key=KEY, expected_bytes=4,
        declared_mime="application/pdf", declared_bytes=4, effective_cap=1024,
        multipart_upload_id="upload", part_size=4, upload_not_after=timezone.now() + timedelta(minutes=5))
    owner = site.owner.rsplit(".", 1)[-1]
    locator = ObjectLocator(bucket="private", key=KEY)
    expected, code, status = PrivateTransportError, "storage_unavailable", 503
    if "staged_forms" in site.path:
        store = module.StageStorage(sdk, sdk, "private")
        if owner == "read_uploaded":
            call = lambda: store.read_uploaded(asset)
        elif owner == "read_range":
            call = lambda: streamed(store.read_range)
        else:
            if site.callee.endswith("get_object"):
                sdk.put_object.side_effect = unavailable("PreconditionFailed", 412)
            call = lambda: store.promote_bytes(asset, b"test", sha256(b"test").hexdigest())
    elif "attachment_storage" in site.path:
        store = module.FinanceStorage(sdk=sdk, browser=sdk, bucket_name="private")
        call = {
            "head": lambda: store.head(KEY),
            "read": lambda: store.read(KEY, maximum=4),
            "reader": lambda: streamed(store.reader),
            "promote": lambda: store.promote(key=KEY, data=b"test", mime="application/pdf", digest="digest"),
        }[owner]
    elif "asset_registration" in site.path:
        monkeypatch.setattr(module, "_client", lambda *_: sdk)
        call = lambda: streamed(module.read_range)
    elif "range_reader" in site.path:
        from apps.maker_formats.errors import FormatError
        expected = FormatError
        call = lambda: module.S3RangeReader(sdk, bucket="private", key=KEY, size=4, etag="etag").read(0, 4)
    else:
        from apps.events.submissions.errors import SubmissionError
        from apps.events.submissions.storage import EventAssetStorage, FrozenObject, SINGLE_LIMIT
        store = EventAssetStorage(sdk, sdk, "private")
        expected = SubmissionError
        if "storage_cleanup" in site.path:
            code = "storage_cleanup_pending"
            _cleanup_pages(site, fault)
            call = lambda: module.delete_keys(store, [KEY])
        elif "storage_promotion" in site.path:
            if owner == "existing":
                call = lambda: module.existing(store, KEY)
            else:
                fault.overrides["head_object"] = lambda **_: (_ for _ in ()).throw(unavailable("NoSuchKey", 404))
                if site.callee.endswith("abort_multipart_upload"):
                    fault.overrides["upload_part_copy"] = lambda **_: (_ for _ in ()).throw(unavailable())
                call = lambda: module.promote(store, source=FrozenObject("staging/" + KEY, 4, "etag", "v1"),
                    target_key=KEY, sha256=sha256(b"test").hexdigest(), mime="application/pdf",
                    canonical_bytes=b"test" if site.callee.endswith("put_object") else None)
        elif owner == "initialize":
            asset.declared_bytes = SINGLE_LIMIT
            call = lambda: store.initialize(asset, now=timezone.now())
        elif owner == "complete":
            # One part of four bytes: as many as the declared size needs, so completion reaches the provider.
            # An override, because the recorder's side effect ignores ``return_value``.
            fault.overrides["list_parts"] = lambda **_: {"Parts": [{"PartNumber": 1, "ETag": "etag", "Size": 4}]}
            call = lambda: store.complete(asset)
        elif owner == "freeze":
            call = lambda: store.freeze(FrozenObject("staging/" + KEY, 4, "etag", "v1"), KEY)
        else:
            call = lambda: store.head(KEY)
    return call, expected, code, status


def _cleanup_pages(site, fault):
    """Drive the five distinct paginator calls without replacing delete_keys."""
    method = site.callee.rsplit(".", 1)[-1]
    count = {"list_object_versions": 0, "list_multipart_uploads": 0}

    def paginator(name):
        def page(**kwargs):
            count[name] += 1
            if name == "list_object_versions":
                if count[name] == 1 and method == "delete_objects":
                    return [{"Versions": [{"Key": KEY, "VersionId": "v1"}]}]
                if count[name] == 2 and method == "delete_object" and site.ordinal == 2:
                    return [{"DeleteMarkers": [{"Key": KEY, "VersionId": "v2"}]}]
            elif count[name] == 1 and method == "abort_multipart_upload":
                return [{"Uploads": [{"Key": KEY, "UploadId": "upload"}]}]
            return [{}]
        result = Mock()
        # Use the same source-line selection as every other SDK operation.
        result.paginate.side_effect = fault._method("paginate", page)
        return result
    fault.sdk.get_paginator.side_effect = paginator
    fault.overrides["head_object"] = lambda **_: (_ for _ in ()).throw(unavailable("NoSuchKey", 404))

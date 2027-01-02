"""A timeout or a closed connection is not "the file is missing". No database, no network.

botocore gives ``ReadTimeoutError`` and ``ConnectionClosedError`` a ``response`` of None. Each caller that
judges a file missing is tried with both, and with a real 404.
"""
import ast
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError, ConnectionClosedError, ConnectTimeoutError, ReadTimeoutError

from apps import provider_errors

OUTAGES = (ReadTimeoutError(endpoint_url="http://storage.invalid"),
           ConnectionClosedError(endpoint_url="http://storage.invalid"),
           ConnectTimeoutError(endpoint_url="http://storage.invalid"))
GONE = ClientError({"Error": {"Code": "404"}, "ResponseMetadata": {"HTTPStatusCode": 404}}, "HeadObject")
ERRORS = [*OUTAGES, GONE]


def _store(error, *methods):
    """A client whose named calls fail with `error`, in a bucket that answers."""
    client = Mock()
    for method in methods:
        getattr(client, method).side_effect = error
    return client


def _outcome(call):
    try:
        return "answered", call()
    except Exception as exc:
        detail = getattr(exc, "detail", None)
        code = getattr(exc, "code", None) or (str(detail.get("code")) if isinstance(detail, dict) else None)
        status = getattr(exc, "status_code", None) or getattr(exc, "status", None)
        return "refused", (type(exc).__name__, code, status)


@pytest.mark.parametrize("error", OUTAGES, ids=lambda e: type(e).__name__)
def test_an_outage_has_no_code_and_no_status(error):
    assert (provider_errors.error_response(error), provider_errors.error_code(error),
            provider_errors.error_status(error)) == ({}, "", None)


def test_a_real_404_is_read():
    assert (provider_errors.error_code(GONE), provider_errors.error_status(GONE)) == ("404", 404)


def _shared(error, monkeypatch):
    from apps.object_storage import is_missing

    return is_missing(error, Mock(), "bucket")


def _saved_details(error, monkeypatch):
    from apps.accounts.saved_details import storage

    monkeypatch.setattr(storage, "client", lambda **_: _store(error, "head_object"))
    return storage.verify_resume(NS(staging_key="stage/one"))


def _stage_read(error, monkeypatch):
    from apps.events.staged_forms.storage import StageStorage

    return StageStorage(_store(error, "head_object"), None, "bucket").read_uploaded(NS(staging_key="stage/one"))


def _stage_promote(error, monkeypatch):
    from apps.events.staged_forms.storage import StageStorage

    return StageStorage(_store(error, "put_object"), None, "bucket").promote_bytes(
        NS(object_key="final/one", declared_mime="application/pdf"), b"x", "0")


def _assets(error, *methods):
    from apps.events.submissions.storage import EventAssetStorage

    return EventAssetStorage(_store(error, *methods), None, "bucket")


def _list_parts(error, monkeypatch):
    return _assets(error, "list_parts").list_parts(NS(staging_key="stage/one", multipart_upload_id="upload"))


def _complete(error, monkeypatch):
    return _assets(error, "head_object").complete(NS(staging_key="stage/one", multipart_upload_id=""))


def _freeze(error, monkeypatch):
    source = NS(key="stage/one", version_id=None, etag="e", size=1)
    return _assets(error, "copy_object").freeze(source, "final/one")


def _cleanup(error, monkeypatch):
    from apps.events.submissions.storage_cleanup import delete_keys

    client = _store(error, "head_object")
    client.get_paginator.return_value.paginate.return_value = []
    return delete_keys(NS(client=client, bucket="bucket"), ["stage/one"])


def _final_lookup(error, monkeypatch):
    from apps.events.submissions.storage_promotion import existing

    return existing(_assets(error, "head_object"), "final/one")


def _payout(error, *methods):
    from apps.payments.event_payouts.attachment_storage import FinanceStorage

    return FinanceStorage(_store(error, *methods), None, "bucket")


def _payout_head(error, monkeypatch):
    return _payout(error, "head_object").head("payout/one")


def _payout_promote(error, monkeypatch):
    return _payout(error, "put_object").promote(key="payout/one", data=b"x", mime="application/pdf", digest="0")


def _backup_check(error, monkeypatch):
    from apps.backup import archive_integrity, storage

    def read_back(*args, **kwargs):
        raise storage.BackupStorageError("unread") from error

    monkeypatch.setattr(storage, "stream_verify", read_back)
    return archive_integrity._read_once(NS(object_key="k", size_bytes=1, archive_sha256="0"))


def _audit_anchor(error, monkeypatch):
    from apps.audit import anchors_object_io

    monkeypatch.setattr(anchors_object_io, "consume", lambda budget: None)
    return anchors_object_io.read_json_object(_store(error, "get_object"), "bucket", "key", dict, None)


def _public_image(name):
    def call(error, monkeypatch):
        from apps.inventory import public_image_storage

        monkeypatch.setattr(public_image_storage, "_client", lambda **_: _store(error, "head_object"))
        return getattr(public_image_storage, name)("image/one")
    return call


def _purge_receipt(error, monkeypatch):
    from apps.makerspaces import purge_object_receipts

    monkeypatch.setattr(purge_object_receipts, "deletion_contract", lambda *_: True)
    return purge_object_receipts.still_stored(_store(error, "head_object"), "bucket", "key")


def _refused(name, code=None, status=None):
    return "refused", (name, code, status)


UNAVAILABLE = _refused("PrivateTransportError", "storage_unavailable", 503)
RETRY = _refused("SubmissionError", "storage_unavailable", 503)
# caller -> (what an outage gives, what a real 404 gives)
CALLERS = {
    "shared": (_shared, ("answered", False), ("answered", True)),
    "saved_details": (_saved_details, _refused("SavedDetailsError", "storage_unavailable", 503),
                      _refused("SavedDetailsError", "upload_missing", 400)),
    "stage_read": (_stage_read, UNAVAILABLE, _refused("PrivateTransportError", "stage_file_invalid", 410)),
    "stage_promote": (_stage_promote, UNAVAILABLE, UNAVAILABLE),
    "list_parts": (_list_parts, RETRY, _refused("SubmissionError", "upload_missing", 410)),
    "complete": (_complete, RETRY, _refused("SubmissionError", "upload_missing", 410)),
    "freeze": (_freeze, RETRY, _refused("SubmissionError", "upload_source_changed", 409)),
    "cleanup": (_cleanup, _refused("SubmissionError", "storage_cleanup_pending", 503),
                ("answered", {"stage/one": {"versions": 0, "markers": 0, "uploads": 0}})),
    "final_lookup": (_final_lookup, RETRY, ("answered", None)),
    "payout_head": (_payout_head, UNAVAILABLE, _refused("PrivateTransportError", "upload_missing", 410)),
    "payout_promote": (_payout_promote, UNAVAILABLE, UNAVAILABLE),
    "backup_check": (_backup_check, ("answered", "unknown"), ("answered", "damaged")),
    "audit_anchor": (_audit_anchor, _refused("AnchorTransportError"), ("answered", None)),
    "image_exists": (_public_image("object_exists"), _refused("StorageUnavailable"), ("answered", False)),
    "image_size": (_public_image("object_size"), _refused("StorageUnavailable"), ("answered", None)),
    "purge_receipt": (_purge_receipt, None, ("answered", False)),
}


@pytest.mark.parametrize("error", ERRORS, ids=lambda e: type(e).__name__)
@pytest.mark.parametrize("caller", CALLERS)
def test_only_a_real_answer_counts_as_missing(caller, error, monkeypatch):
    call, outage, gone = CALLERS[caller]
    got = _outcome(lambda: call(error, monkeypatch))
    if caller == "purge_receipt" and error is not GONE:
        outage = _refused(type(error).__name__)  # raised as it is, so nothing is deleted
    assert got == (gone if error is GONE else outage)


def _reads_response(node):
    if isinstance(node, ast.Attribute) and node.attr == "response":
        return node.value
    if (isinstance(node, ast.Call) and getattr(node.func, "id", "") == "getattr" and len(node.args) > 1
            and getattr(node.args[1], "value", None) == "response"):
        return node.args[0]
    return None


def _exception_name(node):
    text = ast.unparse(node)
    return text.split(".")[0] in {"e", "exc", "error", "err", "cause", "failure", "exception"}


def unsafe_reads(tree):
    """Lines that read an exception's ``response`` outside ``except ClientError``."""
    safe = set()
    for handler in (n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler)):
        if handler.type is not None and ast.unparse(handler.type) == "ClientError":
            safe.update(id(n) for n in ast.walk(handler))
    return [n.lineno for n in ast.walk(tree)
            if (value := _reads_response(n)) is not None and _exception_name(value) and id(n) not in safe]


def test_no_code_reads_an_unknown_errors_response():
    apps = Path(__file__).resolve().parents[1] / "apps"
    # The shared reader, and the payment providers' `requests` errors, read with a second guarded getattr.
    allowed = {"provider_errors.py", "managed_hosting/extra_refund_reading.py"}
    found = [f"{path.relative_to(apps).as_posix()}:{line}" for path in sorted(apps.rglob("*.py"))
             if path.relative_to(apps).as_posix() not in allowed
             for line in unsafe_reads(ast.parse(path.read_text(encoding="utf-8-sig")))]
    assert found == [], "Use apps.provider_errors, or read it inside `except ClientError`: " + ", ".join(found)


def test_the_guard_sees_the_unsafe_pattern():
    source = ('try:\n    go()\nexcept Exception as exc:\n    getattr(exc, "response", {}).get("Error")\n'
              'try:\n    go()\nexcept ClientError as exc:\n    exc.response.get("Error")\n')
    assert unsafe_reads(ast.parse(source)) == [4]

"""D09 adapters for two request bodies that are not DRF serializers (round 3).

* Documented JSON-schema bodies (the signed Device Adapter API): the OpenAPI request IS the raw JSON-Schema
  dict the handler validates with `apps.devices.adapters.schema.errors`. D01 already proves each such
  document is finite and that the validator accepts every boundary and refuses one past it
  (`tests/census/adapters/d01_json_schema.py`). The D09 adapter runs those SAME executable checks for the
  operation, so the decoder oracle is the documented schema, never an invented serializer.
* The tenant-import archive chunk (`TenantImportArchiveChunkView.patch`): the body is an octet stream decoded
  by `OffsetChunkParser` (length from `Content-Length`, 1..8 MiB, refused when short) plus an `Upload-Offset`
  header checked by a digit regex. The adapter executes the real parser on valid, boundary and hostile
  lengths and ties the view to that parser and regex by source.
"""
import inspect
import io
import re
from types import SimpleNamespace

from rest_framework.exceptions import ParseError

from tests.census.adapters.d09_inputs import InputContract, request_reads

CHUNK_VIEW, CHUNK_METHOD = "TenantImportArchiveChunkView", "PATCH"
OFFSET_REGEX = "[0-9]{1,20}"


def view_name(operation):
    return getattr(getattr(operation.callback, "cls", None), "__name__", "")


def documented(operation):
    from tests.census.adapters.d01_json_schema import documented_body
    return documented_body(operation)


def json_body_contract(operation, handler):
    """InputContract when the documented request body is a raw JSON-schema dict, else None."""
    if documented(operation) is None:
        return None
    assert "data" in request_reads(handler), (operation.key, "documented JSON body but the handler reads no request.data")
    return InputContract("json_body", "The request body is the documented JSON-schema dict the handler validates; "
                         "D01's executable finite/boundary/omission checks are run for it (d09_bodies).")


def is_json_body(operation):
    return documented(operation) is not None


def json_body_outcomes(operation):
    from tests.census.adapters.d01_json_schema import assert_boundaries, assert_finite
    document = documented(operation)
    assert document is not None, operation.key
    assert_finite(operation, document)
    assert_boundaries(operation, document)
    assert_boundaries(operation, document, omission=True)
    one = {"path": operation.path, "validated": True, "json_schema_body": True}
    return {"browser": one, "native": one}


def is_binary_chunk(operation):
    return view_name(operation) == CHUNK_VIEW and operation.method == CHUNK_METHOD


def binary_chunk_contract(operation, handler):
    if not is_binary_chunk(operation):
        return None
    assert "data" in request_reads(handler), (operation.key, "the chunk handler no longer reads request.data")
    return InputContract("binary_body", "The body is an octet stream decoded by OffsetChunkParser; its Content-Length "
                         "bounds and the Upload-Offset header are executed by the D09 chunk adapter.")


def parse(length, payload):
    from apps.tenant_migration.import_chunk_parser import OffsetChunkParser
    request = SimpleNamespace(META={"CONTENT_LENGTH": length})
    return OffsetChunkParser().parse(io.BytesIO(payload), parser_context={"request": request})


def binary_chunk_outcomes(operation):
    from apps.tenant_migration.import_chunk_parser import CHUNK_MAX_BYTES, OffsetChunkParser
    cls = operation.callback.cls
    assert list(cls.parser_classes) == [OffsetChunkParser], (operation.key, "the chunk view lost its bounded parser")
    source = inspect.getsource(cls.patch)
    assert 'request.headers.get("Upload-Offset"' in source and f'r"{OFFSET_REGEX}"' in source, (
        operation.key, "the Upload-Offset header is no longer digit-checked")
    assert re.fullmatch(OFFSET_REGEX, "0") and not any(re.fullmatch(OFFSET_REGEX, bad) for bad in (
        "", "-1", "1.5", " 1", "1 ", "abc", "9" * 21))
    assert parse("1", b"a") == b"a" and parse("3", b"abc") == b"abc"
    assert parse(str(CHUNK_MAX_BYTES), b"x" * CHUNK_MAX_BYTES) == b"x" * CHUNK_MAX_BYTES
    for refused in ("", "abc", "-1", "0", "1.5", " 1", "1" * 21, str(CHUNK_MAX_BYTES + 1)):
        try:
            parse(refused, b"abc")
        except ParseError:
            continue
        raise AssertionError((operation.key, "Content-Length accepted", refused))
    for short in (b"", b"ab"):
        try:
            parse("3", short)
        except ParseError:
            continue
        raise AssertionError((operation.key, "a body shorter than Content-Length was accepted", short))
    one = {"path": operation.path, "validated": True, "binary_chunk": True}
    return {"browser": one, "native": one}

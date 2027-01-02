"""Faults selected by the *executed source line*, including repeated SDK methods.

Successful prerequisite calls use real bytes and explicit responses. A reached-site
assertion is outside every expected-failure contract, so a bad fixture cannot xfail.
"""
import inspect
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

from botocore.exceptions import ClientError, ConnectTimeoutError, EndpointConnectionError
from botocore.parsers import ResponseParserError

from tests.census.faults_census_D06 import PRIVATE


class CompletionContractFailure(AssertionError):
    """A reached product boundary violated its exact failure contract."""


def unavailable(code="ServiceUnavailable", status=503):
    return ClientError({"Error": {"Code": code},
                        "ResponseMetadata": {"HTTPStatusCode": status}}, "census")


class StorageFault:
    def __init__(self, site, fault, data=b"test"):
        self.site, self.fault, self.data = site, fault, data
        self.selected_method = site.callee.rsplit(".", 1)[-1]
        self.hits, self.calls, self.bodies = [], [], []
        self.sdk = Mock(name="private_s3")
        self.overrides = {}
        self.error = {
            "timeout": lambda: ConnectTimeoutError(endpoint_url="https://provider.invalid"),
            "connection": lambda: EndpointConnectionError(endpoint_url="https://provider.invalid"),
            "http_503": unavailable,
            # Botocore rejects malformed wire acknowledgements before returning.
            # Do not impose unused metadata on status-only HEAD/DELETE operations.
            "malformed": lambda: ResponseParserError("Invalid provider response"),
        }[fault]()
        from tests.census.outbound_inventory_census_D06 import STORAGE_METHODS
        for method in STORAGE_METHODS:
            getattr(self.sdk, method).side_effect = self._method(method)

    def _method(self, method, success=None):
        def invoke(*args, **kwargs):
            frame = inspect.currentframe().f_back
            selected = False
            try:
                while frame is not None:
                    source = Path(frame.f_code.co_filename).as_posix()
                    if source.endswith("/backend/" + self.site.path):
                        selected = frame.f_lineno == self.site.line
                        break
                    frame = frame.f_back
            finally:
                del frame
            self.calls.append((method, args, kwargs))
            if selected and method == self.selected_method:
                self.hits.append((method, kwargs))
                raise self.error
            if success is not None:
                return success(*args, **kwargs)
            if method in self.overrides:
                return self.overrides[method](*args, **kwargs)
            if method == "get_object":
                body = BytesIO(self.data)
                self.bodies.append(body)
                return {"Body": body, "ContentLength": len(self.data), "VersionId": "v1",
                        "ContentType": "application/pdf", "ETag": "etag"}
            return {"ContentLength": len(self.data), "ContentType": "application/pdf",
                    "VersionId": "v1", "ETag": "etag", "UploadId": "upload",
                    "CopyPartResult": {"ETag": "etag"}, "CopyObjectResult": {"ETag": "etag"}}
        return invoke

    def reached(self):
        assert len(self.hits) == 1, (self.site.key, self.hits, self.calls)


def invoke_failure(call, fault):
    result, error = None, None
    try:
        result = call()
    except Exception as exc:
        error = exc
    try:
        fault.reached()
    except AssertionError as unreached:
        raise unreached from error
    return result, error


def exact_error(error, expected, *, code=None, status=None):
    if type(error) is not expected:
        raise CompletionContractFailure(f"Expected {expected.__name__}, got {type(error).__name__}")
    if code is not None:
        actual = getattr(error, "code", None)
        if actual is None and hasattr(error, "get_codes"):
            actual = error.get_codes()
        if isinstance(actual, dict):
            # DRF APIException.get_codes() mirrors the response structure; the
            # stable domain code is carried by its detail, not the field codes.
            actual = str(error.detail["code"])
        if actual != code:
            raise CompletionContractFailure(f"Expected code {code!r}, got {actual!r}")
    if status is not None:
        actual = getattr(error, "status", getattr(error, "status_code", None))
        if actual != status:
            raise CompletionContractFailure(f"Expected status {status}, got {actual!r}")


def assert_no_secret(records):
    for record in records:
        assert PRIVATE not in record.getMessage()
        assert PRIVATE not in str(record.__dict__)

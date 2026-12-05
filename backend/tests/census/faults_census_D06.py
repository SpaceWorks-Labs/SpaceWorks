"""Deterministic provider answers; no socket, clock sleep or provider credentials."""
import io
import json
from unittest.mock import Mock
from urllib.error import HTTPError, URLError

FAULTS = ("timeout", "connection", "http_503", "malformed")
PRIVATE = "D06-provider-private-body"


class Raw(io.BytesIO):
    def read(self, size=-1, **kwargs):
        return super().read(size)


class Reply:
    def __init__(self, fault, *, body=None):
        self.status = self.status_code = 503 if fault == "http_503" else 200
        self.headers = {"Content-Type": "application/json"}
        self.body = body if body is not None else (
            b"{}" if fault == "http_503" else b"not-json:D06-provider-private-body")
        self.raw = Raw(self.body)
        self.closed = False

    def read(self, size=-1):
        return self.raw.read(size)

    def json(self):
        return json.loads(self.body)

    @property
    def content(self):
        return self.body

    @property
    def text(self):
        return self.body.decode("utf-8")

    def getheader(self, name, default=None):
        return self.headers.get(name, default)

    def getheaders(self):
        return list(self.headers.items())

    def close(self):
        self.closed = True
        self.raw.close()

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()


def urllib_fault(monkeypatch, namespace, fault, *, opener=False):
    response = Reply(fault)
    if fault == "timeout":
        effect = TimeoutError(PRIVATE)
    elif fault == "connection":
        effect = URLError(ConnectionRefusedError(PRIVATE))
    elif fault == "http_503":
        effect = HTTPError("https://provider.invalid", 503, "Unavailable", {}, Raw(b"{}"))
    else:
        effect = None
    call = Mock(side_effect=effect, return_value=response)
    if opener:
        monkeypatch.setattr(namespace, "build_opener", Mock(return_value=Mock(open=call)))
    else:
        monkeypatch.setattr(namespace, "urlopen", call)
    return call, response


def requests_fault(monkeypatch, namespace, method, fault):
    response = Reply(fault)
    effect = {"timeout": namespace.Timeout, "connection": namespace.ConnectionError}.get(fault)
    call = Mock(side_effect=effect(PRIVATE) if effect else None, return_value=response)
    monkeypatch.setattr(namespace, method, call)
    return call, response


def pinned_fault(monkeypatch, module, fault):
    response = Reply(fault)
    connection = Mock()
    if fault in {"timeout", "connection"}:
        connection.request.side_effect = (
            TimeoutError(PRIVATE) if fault == "timeout" else ConnectionRefusedError(PRIVATE))
    connection.getresponse.return_value = response
    monkeypatch.setattr(module, "_PinnedHTTPSConnection", Mock(return_value=connection))
    return connection, response


def assert_sanitized(records):
    for record in records:
        assert PRIVATE not in record.getMessage()
        assert PRIVATE not in str(record.__dict__)


def sdk_fault(sdk, method, fault):
    """Inject botocore's real exception classes at one selected SDK method."""
    from botocore.exceptions import ClientError, ConnectTimeoutError, EndpointConnectionError
    selected = getattr(sdk, method)
    if fault == "malformed":
        if method in {"get_object", "head_object"}:
            selected.return_value = {}
        else:
            # A malformed wire acknowledgement is rejected by botocore before
            # the application sees a dictionary. Do not invent required fields
            # for APIs whose successful Python return is None (upload_fileobj).
            from botocore.parsers import ResponseParserError
            selected.side_effect = ResponseParserError("Invalid provider response")
    elif fault == "timeout":
        selected.side_effect = ConnectTimeoutError(endpoint_url="https://provider.invalid")
    elif fault == "connection":
        selected.side_effect = EndpointConnectionError(endpoint_url="https://provider.invalid")
    else:
        selected.side_effect = ClientError({"Error": {"Code": "ServiceUnavailable"},
            "ResponseMetadata": {"HTTPStatusCode": 503}}, method)
    return selected

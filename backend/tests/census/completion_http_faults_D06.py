"""Real HTTP response objects with transport-only interception; no remote sockets."""
import http.client
import inspect
from pathlib import Path
from unittest.mock import Mock

import httpx
import requests

from tests.census.faults_census_D06 import PRIVATE


class HttpFault:
    def __init__(self, site, fault, monkeypatch, *, wire=False):
        self.site, self.fault, self.hits = site, fault, []
        self.wire, self.monkeypatch = wire, monkeypatch
        self.response = requests.Response()
        self.response.status_code = 503 if fault == "http_503" else 200
        self.response._content = b"not-json"
        self.response._content_consumed = True
        self.response.url = "https://provider.invalid"
        self.response.headers = {"content-type": "application/json"}
        self.calls = []

    def effect(self, library, success=None):
        def invoke(*args, **kwargs):
            frame = inspect.currentframe().f_back
            selected = False
            try:
                while frame is not None:
                    if Path(frame.f_code.co_filename).as_posix().endswith("/backend/" + self.site.path):
                        selected = frame.f_lineno == self.site.line
                        break
                    frame = frame.f_back
            finally:
                del frame
            self.calls.append((args, kwargs))
            if not selected:
                assert success is not None, (self.site.key, args, kwargs)
                return success(*args, **kwargs)
            self.hits.append((args, kwargs))
            if library == "requests":
                if self.fault == "timeout":
                    raise requests.Timeout(PRIVATE)
                if self.fault == "connection":
                    raise requests.ConnectionError(PRIVATE)
                if self.fault == "malformed" and self.wire:
                    raise requests.exceptions.ChunkedEncodingError(PRIVATE)
                # requests.Response already implements the context-manager protocol.
                return self.response
            if self.fault == "timeout":
                raise httpx.ReadTimeout(PRIVATE)
            if self.fault == "connection":
                raise httpx.ConnectError(PRIVATE)
            if self.fault == "malformed" and self.wire:
                raise httpx.RemoteProtocolError(PRIVATE)
            return httpx.Response(503 if self.fault == "http_503" else 200,
                content=b"not-json", request=httpx.Request("POST", "https://provider.invalid"))
        return invoke

    def requests(self, module, method, success=None):
        selected = Mock(side_effect=self.effect("requests", success))
        self.monkeypatch.setattr(module.requests, method, selected)
        return selected

    def httpx(self, method, *, client=False, success=None):
        selected = Mock(side_effect=self.effect("httpx", success))
        if client:
            session = Mock()
            session.__enter__ = Mock(return_value=session)
            session.__exit__ = Mock(return_value=False)
            setattr(session, method, selected)
            self.monkeypatch.setattr(httpx, "Client", Mock(return_value=session))
        else:
            self.monkeypatch.setattr(httpx, method, selected)
        return selected

    def reached(self):
        assert len(self.hits) == 1, (self.site.key, self.hits, self.calls)


def pinned_connection(monkeypatch, fault):
    """Inject below send(), retaining its real pinned exchange/error mapping."""
    from apps import outbound_http
    from tests.census.faults_census_D06 import Reply
    reply = Reply(fault)
    reply.read1 = reply.read
    connection = Mock()
    connection.getresponse.return_value = reply
    if fault == "timeout":
        connection.request.side_effect = TimeoutError(PRIVATE)
    elif fault == "connection":
        connection.request.side_effect = ConnectionRefusedError(PRIVATE)
    elif fault == "malformed":
        connection.getresponse.side_effect = http.client.BadStatusLine(PRIVATE)
    monkeypatch.setattr(outbound_http, "_PinnedHTTPS", Mock(return_value=connection))
    return connection

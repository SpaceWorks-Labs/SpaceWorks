import importlib.util
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import signal
from threading import Thread
import time
from urllib.error import URLError

import pytest


CHECKER = Path(__file__).resolve().parents[3] / "scripts/check-frontend-deployment.py"
REVISION = "a" * 40
DOCUMENT = f'{{"revision":"{REVISION}"}}'.encode()
pytestmark = pytest.mark.skipif(not CHECKER.is_file(), reason="requires the host source checkout")
uses_deadline = pytest.mark.skipif(not hasattr(signal, "setitimer"), reason="requires POSIX timers")


@pytest.fixture
def checker():
    spec = importlib.util.spec_from_file_location("check_frontend_deployment", CHECKER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(("base", "endpoint"), [
    ("https://frontend.example", "https://frontend.example/.well-known/spaceworks-deployment.json"),
    ("https://frontend.example:8443/app/", "https://frontend.example:8443/app/.well-known/spaceworks-deployment.json"),
])
def test_d1_endpoint_uses_the_configured_https_origin(checker, base, endpoint):
    assert checker.metadata_endpoint(base) == endpoint


@pytest.mark.parametrize("base", [
    "", "http://example.test", "//example.test", "https:///path", "https://user@example.test",
    "https://@example.test", "https://example.test?", "https://example.test#secret",
    "https://example.test\\path", "https://example.test:0", "https://example.test:65536",
    "https://example.test:bad", "https://example.test:", "https://[invalid",
    " https://example.test", "https://example.test/a b", "https://example.test/\nmeta",
])
def test_d1_rejects_ambiguous_urls(checker, base):
    with pytest.raises(ValueError):
        checker.metadata_endpoint(base)


class Response:
    def __init__(self, status=200, content_type="application/json", length=None, body=DOCUMENT):
        self.status = status
        self.headers = Message()
        self.headers["Content-Type"] = content_type
        if length is not None:
            self.headers["Content-Length"] = length
        self.body = body
        self.read_sizes = []
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.closed = True

    def read(self, size):
        self.read_sizes.append(size)
        return self.body[:size]


class FakeOpener:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.requests = []

    def open(self, request, timeout):
        self.requests.append((request, timeout))
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response


@uses_deadline
@pytest.mark.parametrize(("response_options", "code", "reads"), [
    ({"status": 302}, "unexpected_status", []),
    ({"content_type": "text/html"}, "invalid_content_type", []),
    ({"length": "1025"}, "invalid_metadata_length", []),
    ({"length": "-1"}, "invalid_metadata_length", []),
    ({"body": b" " * 1025}, "invalid_metadata_length", [1025]),
    ({"body": b'{"revision": null}'}, "revision_mismatch", [1025]),
    ({"body": b'{"revision": "a", "revision": "b"}'}, "request_or_metadata_invalid", [1025]),
    ({"body": b'{"revision": "a", "extra": true}'}, "invalid_metadata", [1025]),
    ({"length": "1024", "body": DOCUMENT.ljust(1024)}, None, [1025]),
])
def test_d2_checks_headers_before_read_and_bounds_exact_metadata(checker, response_options, code, reads):
    response = Response(**response_options)
    opener = FakeOpener([response])
    endpoint = checker.metadata_endpoint("https://example.test")
    assert checker.check_once(opener, endpoint, REVISION) == code
    request, timeout = opener.requests[0]
    prefix = endpoint + "?verification="
    assert request.full_url.startswith(prefix)
    assert len(request.full_url.removeprefix(prefix)) == 32
    assert request.get_header("Cache-control") == "no-cache, no-store"
    assert request.get_header("Accept") == "application/json"
    assert timeout == checker.REQUEST_TIMEOUT
    assert response.closed
    assert response.read_sizes == reads
    assert signal.getitimer(signal.ITIMER_REAL)[0] == 0


@uses_deadline
@pytest.mark.parametrize("recover", [True, False])
def test_d3_retry_budget_redacts_transport_errors(checker, monkeypatch, capsys, recover):
    sentinel = "secret_transport_detail"
    opener = FakeOpener([URLError(sentinel), Response(status=503),
                         Response() if recover else Response(status=503)])
    monkeypatch.setattr(checker, "build_opener", lambda *_handlers: opener)
    monkeypatch.setattr(checker, "ATTEMPTS", 3)
    pauses = []
    monkeypatch.setattr(checker.time, "sleep", pauses.append)
    result = checker.main(["--expected-revision", REVISION, "--url", "https://example.test"])
    assert result == (0 if recover else 1)
    assert pauses == [checker.RETRY_DELAY] * 2
    assert len(opener.requests) == 3
    output = capsys.readouterr()
    assert sentinel not in output.out + output.err
    assert "(request_or_metadata_invalid)" in output.out
    assert ("(retry_budget_exhausted)" in output.out) == (not recover)


def test_d3_invalid_configuration_never_opens_transport(checker, monkeypatch, capsys):
    monkeypatch.setattr(checker, "build_opener", lambda *_args: pytest.fail("transport opened"))
    assert checker.main(["--expected-revision", REVISION, "--url", "https://user:secret@example.test"]) == 1
    assert capsys.readouterr() == ("Frontend verification failed (invalid_configuration).\n", "")


@uses_deadline
def test_d4_loopback_redirect_proxy_and_total_deadline(checker, monkeypatch):
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path.split("?", 1)[0])
            if self.path.startswith("/redirect?"):
                self.send_response(302)
                self.send_header("Location", "/metadata")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(DOCUMENT)))
            self.end_headers()
            if self.path.startswith("/drip?"):
                for byte in DOCUMENT:
                    try:
                        self.wfile.write(bytes([byte]))
                    except OSError:
                        break
                    time.sleep(0.06)
            else:
                self.wfile.write(DOCUMENT)

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            origin = f"http://127.0.0.1:{server.server_port}"
            monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
            monkeypatch.setenv("no_proxy", "")
            opener = checker.build_opener(checker.ProxyHandler({}), checker.RefuseRedirects())
            assert checker.check_once(opener, origin + "/redirect", REVISION) == "unexpected_status"
            assert seen == ["/redirect"]
            assert checker.check_once(opener, origin + "/metadata", REVISION) is None
            monkeypatch.setattr(checker, "REQUEST_TIMEOUT", 0.23)
            start = time.monotonic()
            assert checker.check_once(opener, origin + "/drip", REVISION) == "request_or_metadata_invalid"
            assert time.monotonic() - start < 1.5
            assert signal.getitimer(signal.ITIMER_REAL)[0] == 0
            assert seen == ["/redirect", "/metadata", "/drip"]
        finally:
            server.shutdown()
            thread.join()

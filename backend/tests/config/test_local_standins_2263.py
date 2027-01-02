"""Decision 2263g: the stand-in payment server and webhook receiver exist in DEBUG only."""
import os
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace

import pytest

from apps.integrations import webhooks
from apps.integrations.webhook_validation import UnsafeWebhookUrl, resolve_webhook_target
from apps.local_standins import check_local_standins
from apps.payments.providers import razorpay

BACKEND = Path(__file__).resolve().parents[2]
PAY, HOOK = "http://localhost:5199/v1", "http://localhost:5198"


@pytest.mark.parametrize("name, value, debug, says", [
    ("RAZORPAY_API_ROOT", PAY, "False", "test-only"), ("WEBHOOK_TEST_RECEIVER", HOOK, "False", "test-only"),
    ("RAZORPAY_API_ROOT", "http://pay.example.org:80/v1", "True", "local stand-in"),
    ("RAZORPAY_API_ROOT", "https://api.razorpay.com/v1", "True", "local stand-in"),
    ("WEBHOOK_TEST_RECEIVER", "http://169.254.169.254:80", "True", "local stand-in"),
    ("RAZORPAY_API_ROOT", PAY, "True", ""), ("WEBHOOK_TEST_RECEIVER", HOOK, "True", "")])
def test_the_settings_refuse_to_load_a_stand_in_outside_debug(name, value, debug, says):
    env = {**os.environ, "RAZORPAY_API_ROOT": "", "WEBHOOK_TEST_RECEIVER": "", "DEBUG": debug, "TRUSTED_PROXY_COUNT": "0",
           name: value}
    done = subprocess.run([sys.executable, "-c", "import config.settings_standins"], cwd=BACKEND, env=env,
                          capture_output=True, text=True, timeout=120)
    assert (done.returncode == 0) is (says == ""), done.stderr
    assert says in done.stderr


def test_the_system_check_reports_a_stand_in_outside_debug(settings):
    settings.RAZORPAY_API_ROOT, settings.WEBHOOK_TEST_RECEIVER = PAY, HOOK
    settings.DEBUG = False
    assert [row.id for row in check_local_standins()] == ["integrations.E003", "integrations.E003"]
    settings.DEBUG = True
    assert check_local_standins() == []


@pytest.mark.parametrize("debug, root", [(True, PAY), (False, razorpay.API_ROOT)])
def test_payment_calls_leave_for_the_stand_in_only_in_debug(settings, monkeypatch, debug, root):
    settings.RAZORPAY_API_ROOT, settings.DEBUG = PAY, debug
    called = []

    def urlopen(request, timeout):
        called.append(request.full_url)
        raise TimeoutError

    monkeypatch.setattr(razorpay.urllib.request, "urlopen", urlopen)
    source = SimpleNamespace(secret_key="x", publishable_key="y")
    with pytest.raises(Exception):
        razorpay.RazorpayProvider()._request(source, "GET", "/payment_links/a")
    assert called == [f"{root}/payment_links/a"]


def test_only_the_exact_receiver_is_reachable_and_only_in_debug(settings):
    settings.WEBHOOK_TEST_RECEIVER, settings.DEBUG = HOOK, True
    assert resolve_webhook_target(f"{HOOK}/bench").port == 5198
    for refused in ("http://localhost:5197/bench", "http://127.0.0.1:5198/bench", "https://127.0.0.1/hook",
                    "http://user:pw@localhost:5198/bench", f"{HOOK}/bench#x", "http://example.com/hook"):
        with pytest.raises(UnsafeWebhookUrl):
            resolve_webhook_target(refused)
    settings.DEBUG = False
    with pytest.raises(UnsafeWebhookUrl):
        resolve_webhook_target(f"{HOOK}/bench")


def test_a_signed_message_reaches_the_local_receiver(settings):
    got = []

    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            got.append((self.path, self.headers["X-Test"], self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Receiver)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        origin = f"http://127.0.0.1:{server.server_port}"
        settings.WEBHOOK_TEST_RECEIVER, settings.DEBUG = origin, True
        webhooks._deliver(f"{origin}/bench", b"{}", {"X-Test": "signed"})
    finally:
        server.shutdown()
        server.server_close()
    assert got == [("/bench", "signed", b"{}")]

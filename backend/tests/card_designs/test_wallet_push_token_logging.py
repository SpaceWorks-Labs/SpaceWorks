"""backend-B17 r2 F2: a push token in a request URL never reaches the log (database-free)."""
import logging
import logging.config
from types import SimpleNamespace
from unittest.mock import Mock

import httpx

from apps.card_designs.wallet import apple_push
from config.log_setup import build_logging


class _Capture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def test_an_apple_push_logs_no_token_at_the_default_level(monkeypatch):
    names = ("", "django", "django.request", "django.security", "celery", "apps", "httpx", "httpcore")
    before = [(logging.getLogger(n), logging.getLogger(n).level, list(logging.getLogger(n).handlers),
               logging.getLogger(n).propagate) for n in names]
    token = "secretpushtoken0123"
    devices = Mock()
    devices.filter.return_value.order_by.return_value = [SimpleNamespace(pk=1, push_token=token)]
    real = httpx.Client
    monkeypatch.setattr(apple_push, "apple_for",
                        lambda _space: SimpleNamespace(cert_pem=b"c", key_pem=b"k", pass_type_id="pass.test"))
    monkeypatch.setattr(httpx, "Client",
                        lambda **_kw: real(transport=httpx.MockTransport(lambda _request: httpx.Response(200))))
    capture = _Capture()
    try:
        logging.config.dictConfig(build_logging("INFO", json_output=False))
        logging.getLogger().addHandler(capture)
        result = apple_push.notify(SimpleNamespace(pk=1, makerspace_id=1, devices=devices))
    finally:
        for logger, level, handlers, propagate in before:
            logger.handlers, logger.propagate = handlers, propagate
            logger.setLevel(level)
    assert result.delivered == [1]
    assert not [line for line in capture.lines if token in line]

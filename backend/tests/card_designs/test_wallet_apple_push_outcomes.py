"""backend-B17 F1: one dead or unusable Apple push token never stops the others (database-free)."""
from types import SimpleNamespace
from unittest.mock import Mock

import httpx

from apps.card_designs.wallet import apple_push


class _Client:
    def __init__(self, answers):
        self.answers, self.pushed = answers, []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def post(self, url, **_kwargs):
        token = url.removeprefix(apple_push.APNS)
        self.pushed.append(token)
        answer = self.answers[token]
        if isinstance(answer, Exception):
            raise answer
        status, reason = answer
        return SimpleNamespace(status_code=status, json=lambda: {"reason": reason})


def test_each_device_succeeds_fails_or_is_gone_on_its_own(monkeypatch):
    answers = {"bad\nnewline": httpx.InvalidURL("no"), "gone": (410, "Unregistered"),
               "bad": (400, "BadDeviceToken"), "busy": (503, "Shutdown"), "topic": (400, "BadTopic"),
               "good": (200, "")}
    rows = [SimpleNamespace(pk=n, push_token=token) for n, token in enumerate(answers, 1)]
    devices = Mock()
    devices.filter.return_value.order_by.return_value = rows
    client = _Client(answers)
    monkeypatch.setattr(apple_push, "apple_for",
                        lambda space_id: SimpleNamespace(cert_pem=b"c", key_pem=b"k", pass_type_id="pass.test"))
    monkeypatch.setattr(httpx, "Client", lambda **_kwargs: client)

    result = apple_push.notify(SimpleNamespace(pk=1, makerspace_id=1, devices=devices))

    assert client.pushed == list(answers)
    assert result.delivered == [6]
    assert result.gone == [2, 3]  # only Apple's explicit "gone" answers
    assert result.failed == [1, 4, 5]

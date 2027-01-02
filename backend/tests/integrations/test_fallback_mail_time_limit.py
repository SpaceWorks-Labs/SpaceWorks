"""The fallback mail backend waits for a silent server only so long. No database, no network."""
from django.conf import settings
from django.core.mail import get_connection


def test_the_fallback_connection_carries_the_configured_time_limit():
    assert 1 <= settings.EMAIL_TIMEOUT <= 30
    assert get_connection("django.core.mail.backends.smtp.EmailBackend").timeout == settings.EMAIL_TIMEOUT


def test_a_server_that_stops_answering_ends_the_send(monkeypatch):
    import smtplib

    import pytest

    seen = []

    def silent(self, host, port, source_address=None):
        seen.append(self.timeout)
        raise TimeoutError("no greeting")

    monkeypatch.setattr(smtplib.SMTP, "connect", silent)
    connection = get_connection("django.core.mail.backends.smtp.EmailBackend", host="smtp.invalid", port=25)
    with pytest.raises(TimeoutError):
        connection.open()
    assert seen == [settings.EMAIL_TIMEOUT]

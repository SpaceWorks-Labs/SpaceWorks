"""Decision 2416: the app honours EMAIL_USE_SSL, and the setup probe accepts exactly what the app starts with."""
import importlib
import sys
from pathlib import Path

import pytest

from config.mail_security import smtp_security

ROOT = Path(__file__).resolve().parents[3]


def probe():
    """scripts/cloud_setup is not on the backend path; load its package from the repository."""
    if str(ROOT / "scripts") not in sys.path:
        sys.path.append(str(ROOT / "scripts"))
    return importlib.import_module("cloud_setup.service_probes")


@pytest.mark.parametrize(("tls", "ssl", "expected"), [
    ("auto", "False", (True, False)),  # nothing set: STARTTLS, as before
    ("True", "False", (True, False)),
    ("False", "False", (False, False)),
    ("", "False", (False, False)),  # an empty value read as off before, and still does
    ("auto", "True", (False, True)),  # SSL alone
    ("False", "True", (False, True)),
    ("True", "True", None),
    ("yes", "1", None),
])
def test_the_app_and_the_probe_read_the_two_settings_alike(tls, ssl, expected):
    values = {"EMAIL_HOST": "smtp.example.org", "EMAIL_USE_SSL": ssl}
    if tls != "auto":
        values["EMAIL_USE_TLS"] = tls
    if expected is None:
        with pytest.raises(ValueError, match="set EMAIL_USE_TLS=False"):
            smtp_security(tls, ssl)
    else:
        assert smtp_security(tls, ssl) == expected
    assert probe()._both_on(values) is (expected is None)


@pytest.mark.parametrize("name", ["docker-compose.yml", "docker-compose.prod.yml", "docker-compose.cloud.yml",
                                  "docker-compose.managed.yml"])
def test_every_compose_file_leaves_tls_unset_and_passes_ssl_through(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    assert "EMAIL_USE_TLS: ${EMAIL_USE_TLS:-auto}" in text and "EMAIL_USE_SSL: ${EMAIL_USE_SSL:-False}" in text

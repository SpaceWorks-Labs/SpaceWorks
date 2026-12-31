"""Decision 2416: the app honours EMAIL_USE_SSL, and a new setup is refused the pair an old one keeps."""
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

from config.mail_security import BOTH, smtp_security
from tests.test_host_setup_questions_behavior import BASH

ROOT = Path(__file__).resolve().parents[3]


def probe():
    """scripts/cloud_setup is not on the backend path; load its package from the repository."""
    if str(ROOT / "scripts") not in sys.path:
        sys.path.append(str(ROOT / "scripts"))
    return importlib.import_module("cloud_setup.service_probes")


@pytest.mark.parametrize(("tls", "ssl", "expected", "both"), [
    ("auto", "False", (True, False), False),  # nothing set: STARTTLS, as before
    ("True", "False", (True, False), False),
    ("False", "False", (False, False), False),
    ("", "False", (False, False), False),  # an empty value read as off before, and still does
    ("auto", "True", (False, True), False),  # SSL alone
    ("False", "True", (False, True), False),
    ("True", "True", (True, False), True),  # sends as it did when SSL was ignored; only a new setup is refused it
    ("yes", "1", (True, False), True),
])
def test_the_app_keeps_tls_for_a_pair_that_a_new_setup_is_refused(tls, ssl, expected, both):
    values = {"EMAIL_HOST": "smtp.example.org", "EMAIL_USE_SSL": ssl}
    if tls != "auto":
        values["EMAIL_USE_TLS"] = tls
    assert smtp_security(tls, ssl) == (*expected, both)
    assert probe()._both_on(values) is both


def test_a_running_server_with_both_on_is_warned_at_start_and_by_the_check(settings, caplog):
    from apps.integrations.mail_security_check import tls_and_ssl_check, warn_at_start

    settings.EMAIL_TLS_AND_SSL = False
    warn_at_start()
    assert tls_and_ssl_check() == [] and "EMAIL_USE_SSL" not in caplog.text
    settings.EMAIL_TLS_AND_SSL = True
    warn_at_start()
    assert [(found.id, found.msg) for found in tls_and_ssl_check()] == [("integrations.W2416", BOTH)]
    assert BOTH in caplog.text and "set EMAIL_USE_TLS=False" in BOTH


@pytest.mark.parametrize(("tls", "ssl", "expected"), [("0", "1", "SMTP_SSL"), ("1", "0", "SMTP")])
def test_the_installer_check_connects_the_way_the_app_will(monkeypatch, tls, ssl, expected):
    spec = importlib.util.spec_from_file_location("probe_external_ssl", ROOT / "scripts/installer/probe-external.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    opened = []

    class Server:
        def __init__(self, kind):
            opened.append(kind)

        def __getattr__(self, _name):
            return lambda *args, **kwargs: None

    monkeypatch.setattr(module.smtplib, "SMTP", lambda *a, **k: Server("SMTP"))
    monkeypatch.setattr(module.smtplib, "SMTP_SSL", lambda *a, **k: Server("SMTP_SSL"))
    for name, value in {"HOST": "smtp.example.org", "PORT": "465", "TLS": tls, "SSL": ssl}.items():
        monkeypatch.setenv("SW_PROBE_SMTP_" + name, value)
    module.check_email()
    assert opened == [expected]


@pytest.mark.skipif(not BASH, reason="requires bash")
@pytest.mark.parametrize(("port", "use_ssl", "tls_line", "ssl_line"), [
    ("587", "", "True", "False"), ("465", "", "False", "True"), ("2525", "True", "False", "True")])
def test_the_installer_saves_one_of_the_two(port, use_ssl, tls_line, ssl_line):
    script = ("set -uo pipefail\nsource scripts/installer/outside-services.sh\n"
              "env_setting() { echo \"$1=$2\"; }\nwrite_signin_environment() { :; }\n"
              f"EMAIL_CHOICE=2 SMTP_PORT={port} SMTP_HOST=h SMTP_TLS=Y EMAIL_USE_SSL={use_ssl}\n"
              "write_outside_environment\n")
    out = subprocess.run([BASH, "-c", script], cwd=ROOT, text=True, capture_output=True, timeout=60).stdout
    assert f"EMAIL_USE_TLS={tls_line}" in out and f"EMAIL_USE_SSL={ssl_line}" in out


@pytest.mark.parametrize("name", ["docker-compose.yml", "docker-compose.prod.yml", "docker-compose.cloud.yml",
                                  "docker-compose.managed.yml"])
def test_every_compose_file_leaves_tls_unset_and_passes_ssl_through(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    assert "EMAIL_USE_TLS: ${EMAIL_USE_TLS:-auto}" in text and "EMAIL_USE_SSL: ${EMAIL_USE_SSL:-False}" in text

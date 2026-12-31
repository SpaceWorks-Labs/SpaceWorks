"""Decision 2416: the app honours EMAIL_USE_SSL, and a new setup is refused the pair an old one keeps."""
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from config.mail_security import BOTH, OTHER_PORT, SSL_PORTS, smtp_security
from tests.test_host_setup_questions_behavior import BASH

ROOT = Path(__file__).resolve().parents[3]


def probe():
    """scripts/cloud_setup is not on the backend path; load its package from the repository."""
    if str(ROOT / "scripts") not in sys.path:
        sys.path.append(str(ROOT / "scripts"))
    return importlib.import_module("cloud_setup.service_probes")


# Every pair on every port: what the release before EMAIL_USE_SSL was read did, and what happens now.
TLS_VALUES = ("auto", "", "True", "true", "1", "yes", "False")
SSL_VALUES = ("", "False", "True", "1")
PORTS = (25, 465, 587, 2465, 2525)


def old_result(tls):
    """`env.bool("EMAIL_USE_TLS", default=True)`; EMAIL_USE_SSL was never read."""
    return (True if tls == "auto" else tls in ("True", "true", "1", "yes")), False


@pytest.mark.parametrize("port", PORTS)
@pytest.mark.parametrize("ssl", SSL_VALUES)
@pytest.mark.parametrize("tls", TLS_VALUES)
def test_only_a_direct_ssl_port_changes_what_a_running_server_does(tls, ssl, port):
    asked, explicit = ssl in ("True", "1"), tls in ("True", "true", "1", "yes")
    switched = asked and not explicit and port in (465, 2465)
    warning = "" if switched or not asked else BOTH if explicit else OTHER_PORT
    assert smtp_security(tls, ssl, str(port)) == (*((False, True) if switched else old_result(tls)), warning)
    values = {"EMAIL_USE_SSL": ssl, "EMAIL_PORT": str(port), **({} if tls == "auto" else {"EMAIL_USE_TLS": tls})}
    assert probe()._ignored_ssl(values) is bool(warning)  # a new setup is refused exactly the warned pairs


def test_a_running_server_with_an_ignored_ssl_is_warned_at_web_start_and_by_the_check_command(settings, monkeypatch):
    from apps.integrations.mail_security_check import tls_and_ssl_check
    from config.gunicorn_metrics import when_ready

    said = []
    server = SimpleNamespace(log=SimpleNamespace(warning=said.append))
    for name, value in {"EMAIL_USE_TLS": "auto", "EMAIL_USE_SSL": "True", "EMAIL_PORT": ""}.items():
        monkeypatch.setenv(name, value)
    when_ready(server)
    monkeypatch.setenv("EMAIL_PORT", "465")
    when_ready(server)  # SSL applies there: nothing to say
    assert said == [OTHER_PORT]
    settings.EMAIL_SECURITY_WARNING = BOTH
    monkeypatch.setattr(sys, "argv", ["manage.py", "check"])
    assert [(found.id, found.msg) for found in tls_and_ssl_check()] == [("integrations.W2416", BOTH)]
    monkeypatch.setattr(sys, "argv", ["manage.py", "run_scheduled_tasks"])  # Django checks before every command
    assert tls_and_ssl_check() == []
    settings.EMAIL_SECURITY_WARNING = ""
    monkeypatch.setattr(sys, "argv", ["manage.py", "check"])
    assert tls_and_ssl_check() == []


@pytest.mark.parametrize(("tls", "ssl", "port", "expected"), [
    ("False", "True", "465", ["SMTP_SSL"]), ("", "1", "2465", ["SMTP_SSL"]), ("true", "True", "587", ["SMTP", "starttls"]),
    ("1", "", "587", ["SMTP", "starttls"]), ("", "", "587", ["SMTP", "starttls"]),
    ("", "True", "587", ["SMTP", "starttls"]), ("False", "True", "25", ["SMTP"]), ("", "", "", ["SMTP", "starttls"])])
def test_the_installer_check_connects_the_way_the_app_will(monkeypatch, tls, ssl, port, expected):
    spec = importlib.util.spec_from_file_location("probe_external_ssl", ROOT / "scripts/installer/probe-external.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    opened = []

    class Server:
        def __init__(self, kind):
            opened.append(kind)

        def __getattr__(self, name):
            return lambda *args, **kwargs: opened.append(name) if name == "starttls" else None

    ports = []
    monkeypatch.setattr(module.smtplib, "SMTP", lambda *a, **k: ports.append(a[1]) or Server("SMTP"))
    monkeypatch.setattr(module.smtplib, "SMTP_SSL", lambda *a, **k: ports.append(a[1]) or Server("SMTP_SSL"))
    for name, value in {"HOST": "smtp.example.org", "PORT": port, "TLS": tls, "SSL": ssl}.items():
        monkeypatch.setenv("SW_PROBE_SMTP_" + name, value)
    module.check_email()
    assert opened == expected and ports == [int(port or 587)]


def installer(script, **env):
    preamble = ("set -uo pipefail\nsource scripts/installer/outside-services.sh\n"
                "env_setting() { echo \"$1=$2\"; }\nwrite_signin_environment() { :; }\n")
    return subprocess.run([BASH, "-c", preamble + script], cwd=ROOT, env={**os.environ, "EMAIL_USE_SSL": "", **env},
                          text=True, capture_output=True, timeout=60)


@pytest.mark.skipif(not BASH, reason="requires bash")
@pytest.mark.parametrize(("port", "use_ssl", "tls_line", "ssl_line"), [
    ("587", "", "True", "False"), ("465", "", "False", "True"), ("2465", "True", "False", "True")])
def test_the_installer_saves_one_of_the_two(port, use_ssl, tls_line, ssl_line):
    out = installer(f"EMAIL_CHOICE=2 SMTP_PORT={port} SMTP_HOST=h SMTP_TLS=Y\nwrite_outside_environment\n",
                    EMAIL_USE_SSL=use_ssl).stdout
    assert f"EMAIL_USE_TLS={tls_line}" in out and f"EMAIL_USE_SSL={ssl_line}" in out


@pytest.mark.skipif(not BASH, reason="requires bash")
@pytest.mark.parametrize("port", ["25", "587", "2525"])
def test_the_installer_refuses_ssl_on_another_port_before_saving(port):
    result = installer("SETUP_NON_INTERACTIVE=1\n"
                       f"question() {{ case $1 in EMAIL_CHOICE) EMAIL_CHOICE=2 ;; SMTP_PORT) SMTP_PORT={port} ;; "
                       "*) printf -v \"$1\" x ;; esac; }\nask_outside_email\necho SAVED\n", EMAIL_USE_SSL="True")
    assert result.returncode == 64 and "SAVED" not in result.stdout
    assert f"port 465 or 2465: remove it, or give one of those ports instead of {port}." in result.stderr


def test_the_installer_and_the_rule_name_the_same_ssl_ports():
    shell = (ROOT / "scripts/installer/outside-services.sh").read_text(encoding="utf-8")
    body = shell.split("outside_smtp_ssl() {")[1].split("}\n\n")[0]
    assert tuple(int(found) for found in re.findall(r"== (\d+)", body)) == SSL_PORTS


def test_the_cloud_setup_questions_save_ssl_for_port_465(monkeypatch):
    probe()  # puts scripts/ on the path
    interactive = importlib.import_module("cloud_setup.interactive")
    source = (ROOT / "scripts/cloud_setup/interactive.py").read_text(encoding="utf-8")
    assert "port in mail_security().SSL_PORTS" in source
    assert interactive.mail_security().SSL_PORTS == SSL_PORTS


@pytest.mark.parametrize("name", ["docker-compose.yml", "docker-compose.prod.yml", "docker-compose.cloud.yml",
                                  "docker-compose.managed.yml"])
def test_every_compose_file_leaves_tls_unset_and_passes_ssl_through(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    assert "EMAIL_USE_TLS: ${EMAIL_USE_TLS:-auto}" in text and "EMAIL_USE_SSL: ${EMAIL_USE_SSL:-False}" in text

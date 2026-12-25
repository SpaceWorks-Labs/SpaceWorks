"""apply-settings.sh --domain moves every setting that holds the web address, or none (persona-fx-backup F9)."""
import subprocess

import pytest

from tests.test_control_plane_apply_rollback import record_refresh_and_compose, run_toggle
from tests.test_control_plane_apply_settings import BASH, assert_no_refresh, installation, write_script  # noqa: F401

pytestmark = pytest.mark.skipif(not BASH, reason="requires bash")
TRIAL = b"""SPACEWORKS_RUN_FRONTEND=yes
SPACEWORKS_HOSTING_MODEL='1'
SPACEWORKS_STORAGE='bundled'
SECRET_KEY='keep me'
ALLOWED_HOSTS='localhost,localhost,127.0.0.1,backend'
CORS_ALLOWED_ORIGINS='http://localhost'
CSRF_TRUSTED_ORIGINS='http://localhost'
PLATFORM_STAFF_ORIGINS='http://localhost'
PUBLIC_APP_BASE_URL='http://localhost'
ENABLE_HTTPS='false'
AUTH_COOKIE_SECURE='false'
AUTH_COOKIE_SAMESITE='Lax'
TRUST_X_FORWARDED_PROTO='false'
HTTP_PORT_BIND='127.0.0.1'
PUBLIC_DOMAIN=''
TLS_EMAIL=''
AWS_S3_PUBLIC_ENDPOINT_URL='http://localhost:9000'
PUBLIC_IMAGE_BASE_URL='http://localhost:9000/public-images'
MINIO_CORS_ALLOWED_ORIGINS='http://localhost'
"""
DOMAIN = ["--domain", "Tools.Example.org", "--tls-email", "owner@example.org"]


@pytest.fixture
def server(installation):  # noqa: F811
    root, _ = installation
    # The name service of this test: every name has this server's address unless TEST_NO_DNS is set.
    with (root / "scripts/installer/domain.sh").open("a", newline="\n") as script:
        script.write('\ndomain_addresses() { [[ -n "${TEST_NO_DNS:-}" ]] || echo 203.0.113.9; }\n'
                     "server_public_address() { echo 203.0.113.9; }\n")
    return installation


def values(path):
    rows = (line.partition("=") for line in path.read_text().splitlines() if "=" in line)
    return {name: value.strip("'") for name, _, value in rows}


def test_a_trial_on_localhost_becomes_a_site_with_https(server):
    root, _ = server
    record_refresh_and_compose(root)
    with (root / "scripts/setup-host-orchestration.sh").open("a", newline="\n") as script:
        script.write('eval "$(declare -f refresh_compose_config | sed \'1s/.*/record_env ()/\')"\n'
                     'refresh_compose_config() { record_env && cp "$ROOT/.spaceworks-layer" "$ROOT/refresh-$(cat "$ROOT/refresh-count").layer"; }\n')
    result = run_toggle(server, original=TRIAL, args=DOMAIN)
    assert result.returncode == 72, result.stderr  # Compose is told to fail once, after the records were made
    seen = values(root / "refresh-1.env")
    assert (root / "refresh-1.layer").read_text() == "tls\n"
    origin, files = "https://tools.example.org", "https://files.tools.example.org"
    assert {name: seen[name] for name in (
        "PUBLIC_DOMAIN", "PUBLIC_APP_BASE_URL", "ALLOWED_HOSTS", "CORS_ALLOWED_ORIGINS", "CSRF_TRUSTED_ORIGINS",
        "PLATFORM_STAFF_ORIGINS", "ENABLE_HTTPS", "AUTH_COOKIE_SECURE", "AUTH_COOKIE_SAMESITE", "TLS_EMAIL",
        "TRUST_X_FORWARDED_PROTO", "STORAGE_DOMAIN", "AWS_S3_PUBLIC_ENDPOINT_URL", "PUBLIC_IMAGE_BASE_URL",
        "MINIO_CORS_ALLOWED_ORIGINS", "SECRET_KEY",
    )} == {
        "PUBLIC_DOMAIN": "tools.example.org", "PUBLIC_APP_BASE_URL": origin,
        "ALLOWED_HOSTS": "tools.example.org,localhost,localhost,127.0.0.1,backend",
        "CORS_ALLOWED_ORIGINS": origin, "CSRF_TRUSTED_ORIGINS": origin, "PLATFORM_STAFF_ORIGINS": origin,
        "ENABLE_HTTPS": "true", "AUTH_COOKIE_SECURE": "true", "AUTH_COOKIE_SAMESITE": "None",
        "TLS_EMAIL": "owner@example.org", "TRUST_X_FORWARDED_PROTO": "true", "STORAGE_DOMAIN": files[8:],
        "AWS_S3_PUBLIC_ENDPOINT_URL": files, "PUBLIC_IMAGE_BASE_URL": files + "/public-images",
        "MINIO_CORS_ALLOWED_ORIGINS": origin, "SECRET_KEY": "keep me",
    }
    assert "HTTP_PORT_BIND" not in seen
    # The failed start put everything back: settings, layer and records.
    assert (root / ".env").read_bytes() == TRIAL
    assert (root / ".spaceworks-layer").read_text() == "none\n"
    assert (root / "refresh-2.layer").read_text() == "none\n" and "Rolled back" in result.stderr


@pytest.mark.parametrize("extra, layer, args, changes, words", [
    (b"", "none", DOMAIN, {"TEST_NO_DNS": "1"}, "must have an address first"),
    (b"", "none", DOMAIN[:2], {}, "needs --tls-email"),
    (b"", "none", ["--domain", "https://tools.example.org"], {}, "Invalid --domain"),
    (b"", "none", ["--domain", "203.0.113.9"], {}, "Invalid --domain"),
    (b"SPACEWORKS_HOSTING_MODEL='3'\n", "tls", DOMAIN, {}, "one server with its own website"),
    (b"SPACEWORKS_TUNNEL=cloudflare\n", "tls", DOMAIN, {}, "one server with its own website"),
    (b"PUBLIC_DOMAIN='tools.example.org'\n", "tls", DOMAIN, {}, "already tools.example.org"),
])
def test_a_change_that_cannot_work_changes_nothing(server, extra, layer, args, changes, words):
    root, _ = server
    result = run_toggle(server, original=TRIAL + extra, layer=layer, args=args, **changes)
    assert result.returncode == 64 and words in result.stderr, result.stderr
    assert (root / ".env").read_bytes() == TRIAL + extra
    assert (root / ".spaceworks-layer").read_text() == layer + "\n"
    assert_no_refresh(root)


@pytest.mark.parametrize("current, expected", [
    ("old.org,localhost", "new.org,localhost"), ("a.org,old.org,b.org", "a.org,new.org,b.org"),
    ("a.org", "new.org,a.org"), ("", "new.org"), ("new.org,old.org", "new.org"),
])
def test_only_the_old_address_is_replaced(server, current, expected):
    root, env = server
    result = subprocess.run([BASH, "-euo", "pipefail", "-c", 'source scripts/installer/domain.sh; replace_in_list "$1" old.org new.org',
                             "list", current], cwd=root, env=env, capture_output=True, text=True, timeout=15)
    assert result.stdout == expected, result.stderr

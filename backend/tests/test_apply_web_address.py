"""apply-settings.sh --domain moves every setting that holds the web address, or none (persona-fx-backup F9)."""
import subprocess

import pytest

from tests.test_control_plane_apply_rollback import record_refresh_and_compose, run_toggle
from tests.test_control_plane_apply_settings import BASH, ROOT, assert_no_refresh, installation, write_script  # noqa: F401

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
    (b"PUBLIC_DOMAIN='tools.example.org'\n", "tls", DOMAIN, {}, "finish it with: bash scripts/apply-settings.sh"),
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
    ("a.org", "new.org,a.org"), ("a.org, old.org", "a.org,new.org"), ("", "new.org"), ("new.org,old.org", "new.org"),
])
def test_only_the_old_address_is_replaced(server, current, expected):
    root, env = server
    result = subprocess.run([BASH, "-euo", "pipefail", "-c", 'source scripts/installer/domain.sh; replace_in_list "$1" old.org new.org',
                             "list", current], cwd=root, env=env, capture_output=True, text=True, timeout=15)
    assert result.stdout == expected, result.stderr


def test_the_layer_is_written_before_the_settings(server):
    """A run cut off between the two writes must not look finished (persona-fx-backup-r2 F5)."""
    root, _ = server
    with (root / "scripts/installer/env-file.sh").open("a", newline="\n") as script:  # sourced again by the lock
        script.write('\nenv_file_update() { cp "$ROOT/.spaceworks-layer" "$ROOT/layer-at-write"; return 1; }\n')
    result = run_toggle(server, original=TRIAL, args=DOMAIN)
    assert result.returncode == 1 and "The settings were not changed." in result.stderr
    assert (root / "layer-at-write").read_text() == "tls\n"
    # The refused write puts the layer back as well.
    assert (root / ".spaceworks-layer").read_text() == "none\n" and (root / ".env").read_bytes() == TRIAL


def test_a_run_that_was_cut_off_can_be_started_again(server):
    root, _ = server
    record_refresh_and_compose(root)
    result = run_toggle(server, original=TRIAL, layer="tls", args=DOMAIN)  # the layer is new, the settings are old
    assert result.returncode == 72, result.stderr
    assert values(root / "refresh-1.env")["PUBLIC_DOMAIN"] == "tools.example.org"


@pytest.mark.parametrize("answer, opens", [("exit 60", False), ("printf 526", False), ("printf 530", False), ("printf 403", True)])
def test_an_address_that_does_not_open_is_a_warning_and_the_change_stays(server, answer, opens):
    root, _ = server
    record_refresh_and_compose(root)
    write_script(root / "scripts/spaceworks-compose.sh", "exit 0\n")
    write_script(root / "bin/sleep", "exit 0\n")
    # 526 is Cloudflare in front of the server, refusing its certificate (r3 F5).
    write_script(root / "bin/curl", """
printf '%s\\n' "$*" >> "$SPACEWORKS_UPDATE_INSTALL_DIR/curl.log"
case "$*" in
  *https://files.*) ANSWER ;;
  *health/readiness*) printf 200 ;;
  *control/login*) printf 404 ;;
  *) printf 200 ;;
esac
""".replace("ANSWER", answer))
    docker = root / "bin/docker"
    docker.write_text(docker.read_text().replace(
        '    elif [[ "$container" == backend-cid ]]',
        "    elif [[ \"$3\" == '{{.Image}}' ]]; then echo \"sha256:${container%-cid}\"\n    elif [[ \"$container\" == backend-cid ]]", 1),
        newline="\n")
    result = run_toggle(server, original=TRIAL, args=DOMAIN)
    assert result.returncode == 0, result.stderr
    assert ("https://files.tools.example.org does not open" not in result.stdout) == opens
    assert ("DNS" not in result.stdout and "ports 80 and 443" not in result.stdout) == opens
    assert "https://tools.example.org does not open" not in result.stdout
    public = [line for line in (root / "curl.log").read_text().splitlines() if "--resolve" not in line]
    assert public and not any(" -k" in line for line in public)  # the certificate is really checked
    assert values(root / ".env")["PUBLIC_DOMAIN"] == "tools.example.org"
    assert (root / ".spaceworks-layer").read_text() == "tls\n"


def test_the_wizard_and_the_guide_name_what_keeps_the_old_address():
    for path in ("scripts/change-web-address.sh", "docs/self-hosting.md"):
        text = " ".join((ROOT / path).read_text(encoding="utf-8").split())
        assert "Printed QR codes" in text and "station codes" in text, path
    assert "CORS rule" in text and "If the last run was cut off" in text

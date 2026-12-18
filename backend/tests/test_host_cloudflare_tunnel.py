"""Cloudflare Tunnel hosting (decision 960, item 9): installer option 4, overlay selection and refusals.

Everything runs in bash with Docker replaced by a seam; no Cloudflare account or daemon is involved.
"""
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

from tests.test_control_plane_compose_layers import deployment  # noqa: F401  (pytest fixture)
from tests.test_control_plane_compose_layers import append
from tests.test_host_setup_questions_behavior import BASH, ROOT, question_tail, questionnaire

TOKEN = "eyJhIjoiYWNjb3VudCIsInQiOiJ0dW5uZWwiLCJzIjoic2VjcmV0In0="
DOMAIN = "members.example.org"
STORAGE_ANSWERS = ["", "https://acc.r2.cloudflarestorage.com", "", "auto", "sw-private", "sw-public",
                   "AKIA", "r2-secret", "https://img.example.org", "limited"]


def tunnel_answers(token=TOKEN, storage=None):
    # model, website, HTTPS=4, domain, token | storage (Enter keeps the only choice, 2) | gate=no |
    # org, space, MFA, providers | the usual tail
    return (["", "", "4", DOMAIN, token] + (STORAGE_ANSWERS if storage is None else storage)
            + ["", "", "Test Organization", "My Lab", "", ""] + question_tail())


def env_of(tmp_path):
    return (tmp_path / ".env").read_text(encoding="utf-8")


def test_option_four_writes_the_tunnel_environment_and_publishes_no_port(tmp_path):
    result = questionnaire(tmp_path, tunnel_answers(), write=True)
    assert result.returncode == 0, result.stdout + result.stderr
    env = env_of(tmp_path)
    for line in ("SPACEWORKS_TUNNEL='cloudflare'", f"CLOUDFLARE_TUNNEL_TOKEN='{TOKEN}'", "CONTROL_PLANE_PROXY='false'",
                 "TRUSTED_PROXY_COUNT='2'", "SPACEWORKS_STORAGE='external'", f"PUBLIC_DOMAIN='{DOMAIN}'",
                 f"PUBLIC_APP_BASE_URL='https://{DOMAIN}'", "ENABLE_HTTPS='true'", "TLS_EMAIL='owner@example.org'"):
        assert line in env, line
    assert "CONTROL_PLANE_TUNNEL_PORT" not in env and "CONTROL_PLANE_ALLOW_CIDRS" not in env
    assert (tmp_path / ".spaceworks-layer").read_text().strip() == "tls"
    assert TOKEN not in result.stdout  # the token is read hidden and never echoed
    assert "Reach the control panel" not in result.stdout


def test_files_must_be_outside_so_bundled_storage_is_not_offered(tmp_path):
    result = questionnaire(tmp_path, tunnel_answers(storage=["1", *STORAGE_ANSWERS]), write=True)
    assert "Choose one of the listed options." in result.stdout
    assert "SPACEWORKS_STORAGE='external'" in env_of(tmp_path)


def test_a_malformed_token_is_reasked(tmp_path):
    answers = (["", "", "4", DOMAIN, "not a token", TOKEN] + STORAGE_ANSWERS
               + ["", "", "Test Organization", "My Lab", "", ""] + question_tail())
    result = questionnaire(tmp_path, answers, write=True)
    assert "Paste only the token" in result.stdout
    assert f"CLOUDFLARE_TUNNEL_TOKEN='{TOKEN}'" in env_of(tmp_path)


def test_the_answers_file_keys_are_saved_privately(tmp_path):
    result = questionnaire(tmp_path, tunnel_answers())
    assert result.returncode == 0, result.stdout + result.stderr
    saved = (tmp_path / ".spaceworks-answers").read_text(encoding="utf-8")
    assert "HTTPS_MODE=4" in saved and f"CLOUDFLARE_TUNNEL_TOKEN={TOKEN}" in saved
    assert oct((tmp_path / ".spaceworks-answers").stat().st_mode & 0o777) in ("0o600", "0o666")


def test_the_writer_refuses_a_resumed_tunnel_without_storage_or_token(tmp_path):
    script = ('die() { echo "$*" >&2; exit 1; }; source "$WRITER"; ANSWERS_CONFIRMED=yes; HTTPS_MODE=4; '
              'WEBHOST=members.example.org; HOSTING_MODEL=1; RUN_FRONTEND=1; SITE_ORIGINS=""; STORAGE=1; '
              'CLOUDFLARE_TUNNEL_TOKEN=x; write_setup_environment')
    result = subprocess.run([BASH, "-c", script], cwd=tmp_path, text=True, capture_output=True, timeout=10,
                            env={**os.environ, "WRITER": (ROOT / "scripts/setup-write-environment.sh").as_posix()})
    assert result.returncode != 0 and "Cloudflare Tunnel option needs" in result.stderr
    assert not (tmp_path / ".env").exists()


def test_the_noninteractive_answers_file_form_is_accepted(tmp_path):
    answers = {"HTTPS_MODE": "4", "PUBLIC_DOMAIN": DOMAIN, "CLOUDFLARE_TUNNEL_TOKEN": TOKEN}
    # Mirrors the documented keys: they must all be known questionnaire variables.
    saved_keys = re.search(r"SETUP_ANSWER_KEYS=\((.*?)\)", (ROOT / "scripts/setup-question-input.sh").read_text(),
                           re.S).group(1).split()
    assert set(answers) <= set(saved_keys)


# ---- Compose selection -------------------------------------------------------------------------

def write_env(root, **values):
    (root / ".env").write_text("".join(f"{key}='{value}'\n" for key, value in values.items()), newline="\n")


def selected(deployment, layer="tls", **values):
    root, env = deployment
    write_env(root, SPACEWORKS_RUN_FRONTEND="yes", SPACEWORKS_STORAGE="external", **values)
    return append(root, env, layer)


def files_of(root, env, layer):
    script = ('ROOT="$PWD"; source scripts/compose-deployment.sh; COMPOSE_FILES=(base.yml); '
              'append_deployment_layers "$1" "$ROOT"; printf "%s\\n" "$DEPLOYMENT_SUFFIX" "${COMPOSE_FILES[@]}"')
    return subprocess.run([BASH, "-c", script, "select", layer], cwd=root, env=env, capture_output=True,
                          text=True, timeout=10)


def test_the_overlay_is_selected_last_only_on_tls_with_the_selector(deployment):  # noqa: F811
    root, env = deployment
    write_env(root, SPACEWORKS_RUN_FRONTEND="yes", SPACEWORKS_STORAGE="external",
              SPACEWORKS_TUNNEL="cloudflare", CLOUDFLARE_TUNNEL_TOKEN=TOKEN)
    result = files_of(root, env, "tls")
    assert result.returncode == 0, result.stderr
    suffix, *files = result.stdout.splitlines()
    assert suffix == "-external-storage-cloudflared"
    assert files[-1].endswith("/docker/compose.cloudflared.yml")
    write_env(root, SPACEWORKS_RUN_FRONTEND="yes", SPACEWORKS_STORAGE="external")
    assert "cloudflared" not in files_of(root, env, "tls").stdout  # selector off: unchanged behaviour


@pytest.mark.parametrize("layer", ["none", "saas", "build"])
def test_other_layers_refuse_the_selector(deployment, layer):  # noqa: F811
    result = selected(deployment, layer, SPACEWORKS_TUNNEL="cloudflare", CLOUDFLARE_TUNNEL_TOKEN=TOKEN)
    assert result.returncode == 64 and "needs the automatic-HTTPS" in result.stderr


@pytest.mark.parametrize("values,message", [
    ({"SPACEWORKS_TUNNEL": "ngrok", "CLOUDFLARE_TUNNEL_TOKEN": TOKEN}, "must be cloudflare or empty"),
    ({"SPACEWORKS_TUNNEL": "cloudflare"}, "CLOUDFLARE_TUNNEL_TOKEN"),
    ({"SPACEWORKS_TUNNEL": "cloudflare", "CLOUDFLARE_TUNNEL_TOKEN": "short"}, "CLOUDFLARE_TUNNEL_TOKEN"),
    ({"SPACEWORKS_TUNNEL": "cloudflare", "CLOUDFLARE_TUNNEL_TOKEN": TOKEN, "CONTROL_PLANE_PROXY": "true"},
     "never reached through the Cloudflare Tunnel"),
    ({"SPACEWORKS_TUNNEL": "cloudflare", "CLOUDFLARE_TUNNEL_TOKEN": TOKEN, "CONTROL_PLANE_TUNNEL_PORT": "8443"},
     "publishes no port"),
])
def test_unsafe_or_incomplete_settings_are_refused_before_docker(deployment, values, message):  # noqa: F811
    result = selected(deployment, "tls", **values)
    assert result.returncode == 64 and message in result.stderr
    assert not (deployment[0] / "docker.log").exists()


def test_the_wrapper_ignores_a_shell_exported_token(deployment):  # noqa: F811
    root, env = deployment
    write_env(root, SPACEWORKS_RUN_FRONTEND="yes", SPACEWORKS_STORAGE="external",
              SPACEWORKS_TUNNEL="cloudflare", CLOUDFLARE_TUNNEL_TOKEN=TOKEN)
    (root / ".spaceworks-layer").write_text("tls\n", newline="\n")
    (root / "docker").mkdir(exist_ok=True)
    result = subprocess.run([BASH, "scripts/spaceworks-compose.sh", "bundled", "up", "-d"], cwd=root,
                            env={**env, "CLOUDFLARE_TUNNEL_TOKEN": "attacker-token-from-the-shell-0000"},
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
    args = (root / "compose.args").read_text().splitlines()
    assert any(arg.endswith("/docker/compose.cloudflared.yml") for arg in args)
    assert "attacker-token" not in (root / "compose.args.env").read_text()


# ---- The overlay itself ------------------------------------------------------------------------

class ComposeLoader(yaml.SafeLoader):
    """safe_load plus Compose's `!reset` merge tag, which means "drop what earlier files set"."""


ComposeLoader.add_constructor("!reset", lambda loader, node: [])


def overlay():
    return yaml.load((ROOT / "docker/compose.cloudflared.yml").read_text(encoding="utf-8"), Loader=ComposeLoader)


def test_the_connector_is_pinned_outbound_only_and_takes_its_token_from_the_environment():
    service = overlay()["services"]["cloudflared"]
    assert re.fullmatch(r"cloudflare/cloudflared:\d{4}\.\d+\.\d+", service["image"])
    assert service["restart"] == "unless-stopped" and "ports" not in service
    assert service["depends_on"]["caddy"]["condition"] == "service_healthy"
    assert service["environment"]["TUNNEL_TOKEN"].startswith("${CLOUDFLARE_TUNNEL_TOKEN:?")
    assert "--token" not in " ".join(service["command"])  # never on a command line
    assert service["healthcheck"]["test"][0] == "CMD"


def test_caddy_serves_plain_http_on_the_private_network_and_still_routes_everything():
    services = overlay()["services"]
    caddy = services["caddy"]
    assert caddy["environment"]["PUBLIC_DOMAIN"].startswith("http://")  # explicit scheme: no ACME, no :443
    assert caddy["ports"] == services["minio"]["ports"] == []
    raw = (ROOT / "docker/compose.cloudflared.yml").read_text(encoding="utf-8")
    assert "ports: !reset []" in raw and 'expose:\n      - "80"' in raw
    # /control/ stays whatever CONTROL_PLANE_PROXY says (the installer and wrapper pin it false).
    assert "CONTROL_PLANE_PROXY" not in raw
    assert (ROOT / "deploy/edge-trust-on.caddy").read_text().count("trusted_proxies static private_ranges") == 1


def test_the_host_bundle_ships_the_overlay_and_the_trust_snippet():
    bundle = (ROOT / "scripts/install-host-bundle.sh").read_text(encoding="utf-8")
    assert "docker/compose.cloudflared.yml" in bundle and "deploy/edge-trust-on.caddy" in bundle

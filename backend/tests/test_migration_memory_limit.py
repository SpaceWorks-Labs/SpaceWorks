"""The database setup job gets enough memory, runs without the app, and a kill for lack of memory is explained."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
BASH = shutil.which("bash")
FILES = ("docker-compose.prod.yml", "docker-compose.cloud.yml", "docker-compose.managed.yml",
         "docker-compose.managed-brokerless.yml")
needs_repo = pytest.mark.skipif(not (ROOT / FILES[0]).exists(), reason="requires the repository files")
needs_bash = pytest.mark.skipif(not BASH, reason="requires bash")


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


@needs_repo
def test_every_place_names_the_same_default():
    # Plain Django alone needs about 1.5 GB for the whole migration history.
    found = {name: re.findall(r"SPACEWORKS_MIGRATION_MEM_LIMIT(?::-|=|` \| `)(\w+)", read(name))
             for name in (*FILES, ".env.example", ".env.production.example", "docs/environment-operations.md")}
    assert found == {name: ["2048m"] for name in found}
    # A 2 GB server gets through the setup only with swap: nothing may forbid it.
    assert not [name for name in FILES if "memswap_limit" in read(name)]
    assert "SPACEWORKS_MIGRATION_MEM_LIMIT=3072m" in read("scripts/cleanup-run-once.sh")
    assert "It may use ${limit:-2048m}" in read("scripts/cleanup-run-once.sh")


@needs_repo
@pytest.mark.parametrize("name", FILES[:2])
def test_the_app_starts_only_after_the_database_setup(name):
    services = yaml.safe_load(read(name))["services"]
    assert services["orchestration-ready"]["depends_on"]["migrate"]["condition"] == "service_completed_successfully"
    for service in {"backend", "live", "worker", "beat", "cron"} & services.keys():
        assert services[service]["depends_on"]["orchestration-ready"]["condition"] == "service_completed_successfully"


def shell(tmp_path, body, *, state="137 true", settings=""):
    (tmp_path / ".env").write_text(settings, encoding="utf-8", newline="\n")
    program = f"""set -euo pipefail
ROOT=$PWD
source "$REPO/scripts/compose-deployment.sh"
source "$REPO/scripts/cleanup-run-once.sh"
source "$REPO/scripts/installer/update-backup.sh"
COMPOSE=(compose)
say() {{ :; }}
compose() {{
  case "$*" in
    'ps -a -q migrate') echo container ;;
    'up -d --wait '*) ;;
    'up -d orchestration-ready '*) return 1 ;;
    *) return 99 ;;
  esac
}}
docker() {{ [[ "$1" == inspect ]] && echo '{state}'; }}
{body}
"""
    return subprocess.run([BASH, "-c", program], cwd=tmp_path, text=True, capture_output=True, timeout=60,
                          env={**os.environ, "REPO": ROOT.as_posix()})


@needs_repo
@needs_bash
@pytest.mark.parametrize("state, explained", [
    ("137 true", True), ("137 false", True), ("1 true", True), ("1 false", False), ("0 false", False),
])
def test_a_failed_update_explains_only_a_lack_of_memory(tmp_path, state, explained):
    result = shell(tmp_path, "prepare_update_runtime", state=state)
    assert result.returncode == 1, result.stderr
    assert ("ran out of memory" in result.stderr) == explained, result.stderr
    assert ("SPACEWORKS_MIGRATION_MEM_LIMIT=" in result.stderr) == explained


@needs_repo
@needs_bash
def test_the_message_names_the_limit_in_use(tmp_path):
    assert "It may use 2048m." in shell(tmp_path, "explain_migration_memory").stderr
    own = shell(tmp_path, "explain_migration_memory", settings="SPACEWORKS_MIGRATION_MEM_LIMIT=2500m\n")
    assert own.returncode == 0 and "It may use 2500m." in own.stderr, own.stderr


@needs_repo
@needs_bash
def test_the_message_never_hides_the_first_error(tmp_path):
    body = "compose() { return 1; }; explain_migration_memory; echo went-on"
    result = shell(tmp_path, body)
    assert result.returncode == 0 and result.stdout.strip() == "went-on" and not result.stderr

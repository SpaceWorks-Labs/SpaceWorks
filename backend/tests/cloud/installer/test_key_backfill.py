"""Legacy key generation requires unused-state proof; configured keys never rotate."""
import base64
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[4]
BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(not BASH, reason="requires Bash")


def run(root, proof="1|1", steps="plan_key_backfill\napply_key_backfill\n", **supplied):
    return subprocess.run([BASH, "-c", '''set -euo pipefail
die() { echo "$*" >&2; exit 1; }
compose() { printf '%s\n' "$PROOF"; }
COMPOSE=(compose)
source "$REPO/scripts/compose-deployment.sh"
source "$REPO/scripts/setup-question-input.sh"
source "$REPO/scripts/setup-write-environment.sh"
source "$REPO/scripts/installer/key-backfill.sh"
''' + steps], env={**os.environ, "ROOT": root.as_posix(), "REPO": ROOT.as_posix(), "PROOF": proof, **supplied},
        cwd=root, capture_output=True, text=True, timeout=15)


def backfill(root, supplied):
    return run(root, steps="backfill_absent_continuity_keys\n", **supplied)


def test_unused_keys_are_independent_and_seeded_once(tmp_path):
    (tmp_path / ".env").write_text("SECRET_KEY=existing\n")
    first = run(tmp_path)
    assert first.returncode == 0, first.stderr
    original = (tmp_path / ".env").read_bytes()
    master = re.search(rb"^PII_MASTER_KEY='?([^'\r\n]+)'?\r?$", original, re.M)[1]
    search = re.search(rb"^PII_SEARCH_HASH_KEY='?([^'\r\n]+)'?\r?$", original, re.M)[1]
    assert len(base64.urlsafe_b64decode(master)) == len(base64.urlsafe_b64decode(search)) == 32
    assert master != search and master.decode() not in first.stdout + first.stderr
    second = run(tmp_path, "invalid-unused-proof-not-needed-for-configured-keys")
    assert second.returncode == 0 and (tmp_path / ".env").read_bytes() == original


@pytest.mark.parametrize("proof", ["0|1", "1|0", "0|0", "invalid"])
def test_existing_key_use_or_unknown_proof_cannot_create_replacement_material(tmp_path, proof):
    original = b"SECRET_KEY=existing\nPII_MASTER_KEY=\nPII_SEARCH_HASH_KEY=\n"
    (tmp_path / ".env").write_bytes(original)
    result = run(tmp_path, proof)
    assert result.returncode != 0 and (tmp_path / ".env").read_bytes() == original


@pytest.mark.parametrize("supplied", [
    {"PUSH_TOKEN_HMAC_KEY": "recovered\\key"}, {"PUSH_TOKEN_HMAC_KEY": "recovered-key"},
    {"EMAIL_HOST": "mail.example.org\nINJECTED=1"}])
def test_a_refused_supplied_setting_stops_before_the_first_new_key(tmp_path, supplied):
    original = b"SECRET_KEY=existing\nPUSH_TOKEN_HMAC_KEY=stored-key\n"
    (tmp_path / ".env").write_bytes(original)
    result = run(tmp_path, **supplied)
    assert result.returncode != 0 and (tmp_path / ".env").read_bytes() == original
    assert "stored-key" not in result.stderr and "INJECTED" not in result.stderr


def test_a_retry_takes_the_recovered_keys_a_refused_run_was_given(tmp_path):
    root = tmp_path
    (root / ".env").write_bytes(b"SECRET_KEY='kept'\n")
    push = "recovered-push-key-0123456789-0123456789"
    bad = {"PUSH_TOKEN_HMAC_KEY": push, "EVENT_REGISTRATION_CREDENTIAL_KEYS": "last\\key"}
    assert backfill(root, bad).returncode != 0
    assert (root / ".env").read_bytes() == b"SECRET_KEY='kept'\n"
    result = backfill(root, {"PUSH_TOKEN_HMAC_KEY": push})
    assert result.returncode == 0, result.stderr
    assert f"PUSH_TOKEN_HMAC_KEY='{push}'\n" in (root / ".env").read_text()


def test_a_recovered_key_is_never_silently_dropped_for_another_stored_one(tmp_path):
    root = tmp_path
    original = b"SECRET_KEY='kept'\nPUSH_TOKEN_HMAC_KEY='generated-by-an-earlier-run'\n"
    (root / ".env").write_bytes(original)
    result = backfill(root, {"PUSH_TOKEN_HMAC_KEY": "recovered-push-key"})
    assert result.returncode != 0 and (root / ".env").read_bytes() == original
    assert "already holds another value than the one you gave" in result.stderr
    assert "run the command again without PUSH_TOKEN_HMAC_KEY" in result.stderr
    assert "generated-by" not in result.stderr and "recovered-push-key" not in result.stderr
    same = backfill(root, {"PUSH_TOKEN_HMAC_KEY": "generated-by-an-earlier-run"})
    assert same.returncode == 0, same.stderr


def test_aws_broker_does_not_generate_an_unused_local_master(tmp_path):
    (tmp_path / ".env").write_text("PII_KEY_BROKER=aws_kms\n")
    result = run(tmp_path)
    assert result.returncode == 0, result.stderr
    data = (tmp_path / ".env").read_text()
    assert "PII_MASTER_KEY=" not in data and "PII_SEARCH_HASH_KEY=" in data


def test_invalid_existing_key_refuses_before_changes_without_echoing_value(tmp_path):
    original = b"PII_MASTER_KEY=invalid-key-do-not-echo\n"
    (tmp_path / ".env").write_bytes(original)
    result = run(tmp_path)
    assert result.returncode != 0 and (tmp_path / ".env").read_bytes() == original
    assert "invalid-key-do-not-echo" not in result.stdout + result.stderr

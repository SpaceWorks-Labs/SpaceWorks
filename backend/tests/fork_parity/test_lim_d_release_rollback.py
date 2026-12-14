"""Release rollback refuses unsafe input and durably records the restored version."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts/installer/update-rollback-record.py"
REPO = "SpaceWorks-Labs/SpaceWorks"
OLD = "0.9.3-main.29.c1f9518a5eed"
NEW = "1.0.0-main.129.123456789abc"
DUMP = "pre-h1-20261214T010203Z-12.dump"
CONFIG = "host-config-20261214T010203Z-12"
IDENTITY = "makerspace_manager|16384"

pytestmark = pytest.mark.skipif(os.name != "posix" or not (ROOT / "install.sh").is_file(),
                                reason="release rollback records use POSIX host permissions")


def run(action, root, *args):
    return subprocess.run([sys.executable, str(SCRIPT), action, str(root), REPO, *args],
                          capture_output=True, text=True, check=False, timeout=10)


def assert_refused(result):
    assert result.returncode == 1
    assert result.stderr.split(":", 1)[0] == "rollback_backup_unverified"
    assert result.stdout == ""


@pytest.fixture
def deployment(tmp_path):
    backups = tmp_path / "backups"
    backups.mkdir(mode=0o700)
    dump = backups / DUMP
    dump.write_bytes(b"pre-update data")
    dump.chmod(0o600)
    config = backups / CONFIG
    config.mkdir(mode=0o700)
    (config / "files").write_text("present .env\n", encoding="utf-8")
    (config / ".env").write_text("PRIVATE=preserved\n", encoding="utf-8")
    (config / "VERSION").write_text("0.9.3\n", encoding="utf-8")
    (config / "docker-compose.prod.yml").write_text("services: {}\n", encoding="utf-8")
    (tmp_path / ".spaceworks-version").write_text(NEW + "\n", encoding="utf-8")
    return tmp_path


def prepare(deployment):
    result = run("prepare", deployment, OLD, NEW, IDENTITY, DUMP, CONFIG)
    assert result.returncode == 0, result.stderr


def test_missing_record_refuses_even_when_backup_files_exist(deployment):
    assert_refused(run("verify", deployment))
    assert not (deployment / "deployment.log").exists()


@pytest.mark.parametrize("changed", [DUMP, f"{CONFIG}/.env"])
def test_changed_content_refuses_before_rollback_is_logged(deployment, changed):
    prepare(deployment)
    result = run("verify", deployment)
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == [OLD, NEW, IDENTITY, DUMP, CONFIG, "prepared"]
    (deployment / "backups" / changed).write_text("different", encoding="utf-8")
    assert_refused(run("verify", deployment))
    assert not (deployment / "deployment.log").exists()


def test_rollback_completion_consumes_the_snapshot_and_records_both_releases(deployment):
    prepare(deployment)
    assert_refused(run("complete", deployment))
    for phase in ("restoring", "restored", "complete"):
        result = run(phase, deployment)
        assert result.returncode == 0, result.stderr
    log = (deployment / "deployment.log").read_text(encoding="utf-8").splitlines()
    assert [entry.split(" ", 1)[1] for entry in log] == [
        f"rollback_{phase} {NEW} -> {OLD} backups/{DUMP}"
        for phase in ("restoring", "restored", "complete")
    ]
    assert json.loads((deployment / ".spaceworks-rollback.json").read_text())["phase"] == "complete"
    assert_refused(run("verify", deployment))


def test_record_for_a_different_release_cannot_restore(deployment):
    prepare(deployment)
    (deployment / ".spaceworks-version").write_text("1.0.1-main.130.111111111111\n", encoding="utf-8")
    assert_refused(run("verify", deployment))

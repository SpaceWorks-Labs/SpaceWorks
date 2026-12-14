"""Release rollback refuses unsafe input and durably records the restored version."""

import json
import os
from pathlib import Path
import shutil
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
LOSS = DUMP.replace("pre-h1", "before-rollback-pre-h1").replace(".dump", ".loss.json")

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
    baseline = backups / f"{DUMP}.state.json"
    baseline.write_text('{"authority": {}, "money": {}}', encoding="utf-8")
    baseline.chmod(0o600)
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


@pytest.mark.parametrize("changed", [DUMP, f"{DUMP}.state.json", f"{CONFIG}/.env"])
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
    report = deployment / "backups" / LOSS
    report.write_text('{"authority": [], "reconciliation": []}', encoding="utf-8")
    report.chmod(0o600)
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


def test_resume_refuses_when_the_preserved_loss_report_has_changed(deployment):
    prepare(deployment)
    report = deployment / "backups" / LOSS
    report.write_text('{"authority": [], "reconciliation": []}', encoding="utf-8")
    report.chmod(0o600)
    result = run("restoring", deployment)
    assert result.returncode == 0, result.stderr
    report.write_text("changed", encoding="utf-8")
    assert_refused(run("verify", deployment))


@pytest.mark.parametrize(("change", "accept", "status"), [
    (False, 0, 0),
    (True, 0, 65),
    (True, 1, 0),
])
def test_loss_admission_groups_rows_and_requires_explicit_acceptance(deployment, change, accept, status):
    bash = shutil.which("bash")
    if bash is None or shutil.which("python3") is None:
        pytest.skip("The rollback hook requires Bash and Python 3.")
    report = deployment / "probe.json"
    refund = {"table": "payments_refund", "id": 17, "status": "open",
              "row": {"external_refund_id": "re_private"}}
    report.write_text(json.dumps({"schema": 1, "backup": DUMP, "authority": [],
                                  "reconciliation": [refund] if change else []}), encoding="utf-8")
    shell = r"""
    set -euo pipefail
    source "$1"
    ROOT="$2" backup_name="$3" ACCEPT_POST_UPDATE_LOSS="$4"
    name=spaceworks oid=17 uuid=
    rollback_state_run() { cat "$ROOT/probe.json"; }
    say() { printf '%s\n' "$*"; }
    die() { printf '%s\n' "$*" >&2; exit 1; }
    check_rollback_loss preview
    check_rollback_loss preserve
    """
    result = subprocess.run(
        [bash, "-c", shell, "rollback-loss", str(SCRIPT.with_name("update-rollback-state.sh")),
         str(deployment), DUMP, str(accept)],
        capture_output=True, text=True, check=False, timeout=15,
    )
    assert result.returncode == status, result.stderr
    if status:
        assert result.stderr.split(":", 1)[0] == "rollback_post_update_loss"
        assert not (deployment / "backups" / LOSS).exists()
    else:
        preserved = deployment / "backups" / LOSS
        assert json.loads(preserved.read_bytes()) == json.loads(report.read_bytes())
        assert preserved.stat().st_mode & 0o777 == 0o600
    assert ("payments_refund (1): 17" in result.stdout) == change
    assert "re_private" not in result.stdout + result.stderr

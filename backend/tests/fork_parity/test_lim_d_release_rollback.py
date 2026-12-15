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
    baseline = backups / f"{DUMP}.state.json"
    baseline.write_text(json.dumps({"schema": 2, "backup": DUMP, "tables": []}), encoding="utf-8")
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
    record_checkpoint(deployment)
    result = run("verify", deployment)
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == [OLD, NEW, IDENTITY, DUMP, CONFIG, "prepared", "checkpoint"]
    (deployment / "backups" / changed).write_text("different", encoding="utf-8")
    assert_refused(run("verify", deployment))
    assert not (deployment / "deployment.log").exists()


def test_rollback_completion_consumes_the_snapshot_and_records_both_releases(deployment):
    prepare(deployment)
    record_checkpoint(deployment)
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


def test_deployed_release_requires_a_migration_checkpoint(deployment):
    prepare(deployment)
    assert_refused(run("verify", deployment))


def test_old_replay_journal_refuses(deployment):
    prepare(deployment)
    journal = deployment / ".spaceworks-rollback.json"
    record = json.loads(journal.read_text())
    journal.write_text(json.dumps({**record, "schema": 1, "phase": "restored", "loss": "old digest"}))
    assert_refused(run("verify", deployment))


def record_checkpoint(deployment):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "checkpoint", str(deployment), REPO],
        input=json.dumps({"schema": 2, "backup": DUMP, "tables": []}),
        capture_output=True, text=True, check=False, timeout=10,
    )
    assert result.returncode == 0, result.stderr


def exercise_rollback(deployment, *, change="none", fail_start=False):
    tools = SCRIPT.parent
    (deployment / "update-tools").mkdir(exist_ok=True)
    (deployment / "ops").mkdir(exist_ok=True)
    (deployment / "ops/database-pointer.env").touch()
    (deployment / "docker-compose.prod.yml").write_text("x-spaceworks-host-orchestration: {}\n")
    shell = r"""
    set -euo pipefail
    ROOT="$1" tools="$2" cli="$3" SPACEWORKS_REPOSITORY="$4" CHANGE="$5" FAIL_START="$6"
    OPS_DIR="$ROOT/ops" HOST_STATE_DIR="$ROOT/state"
    SPACEWORKS_OPERATION_LOCK_HELD=1 VERSION_FILE="$ROOT/.spaceworks-version"
    APP_SERVICE=backend WORKER_SERVICES=(worker beat live) COMPOSE=(compose)
    UPDATE_SCRIPT_DIR="$ROOT/update-tools" BUNDLE_STAGE=
    MAKERSPACE_BACKEND_IMAGE=example/backend MAKERSPACE_FRONTEND_IMAGE=example/frontend
    source "$tools/update-rollback-state.sh"
    source "$tools/update-restore-release.sh"
    note() { printf '%s\n' "$*" >> "$ROOT/commands"; }
    say() { printf '%s\n' "$*"; }
    die() { printf '%s\n' "$*" >&2; exit 1; }
    compose() {
      note "$MAKERSPACE_IMAGE_TAG $*"
      [[ "$1" != up || "$FAIL_START" != 1 ]]
    }
    deployment_value() {
      case "$1" in
        SPACEWORKS_DATABASE) printf 'external' ;;
        SPACEWORKS_RUN_FRONTEND) printf 'no' ;;
      esac
    }
    admit_privileged_target() {
      SPACEWORKS_PRIVILEGED_TARGET_NAME=makerspace_manager
      SPACEWORKS_PRIVILEGED_TARGET_OID=16384
      SPACEWORKS_PRIVILEGED_TARGET_UUID=upgraded
    }
    rollback_record() {
      local action="$1"; shift
      "$cli" "$tools/update-rollback-record.py" "$action" "$ROOT" "$SPACEWORKS_REPOSITORY" "$@"
    }
    rollback_state_run() {
      note "$1"
      if [[ "$1" == compare && ( "$CHANGE" == early ||
           ( "$CHANGE" == late && -e "$ROOT/.spaceworks-rollback-active" ) ) ]]; then
        post_update_activity
      fi
    }
    rollback_require_image() { :; }
    rollback_check_container() { :; }
    rollback_database_step() { note "db $1"; }
    preserve_pre_rollback_database() { note "preserve current database"; }
    rollback_restore_host() { note "restore host"; }
    deployment_services() { :; }
    wait_for_backend() { note "ready"; }
    refresh_update_proxy_edges() { note "edges"; }
    restore_previous_release
    """
    return subprocess.run(
        ["bash", "-c", shell, "rollback", str(deployment), str(tools), sys.executable, REPO,
         change, str(int(fail_start))],
        capture_output=True, text=True, check=False, timeout=15,
    )


def test_post_update_activity_refuses_before_stopping_current_release(deployment):
    prepare(deployment)
    record_checkpoint(deployment)
    result = exercise_rollback(deployment, change="early")
    assert (result.returncode, result.stderr.split(":", 1)[0]) == (65, "rollback_post_update_activity")
    assert "Roll forward with a fixed release" in result.stderr
    assert (deployment / "commands").read_text().splitlines() == ["compare"]
    assert (deployment / ".spaceworks-version").read_text().strip() == NEW
    assert not (deployment / ".spaceworks-rollback-active").exists()
    assert not (deployment / "deployment.log").exists()


def test_activity_between_backup_and_migrations_cannot_be_rebaselined(deployment):
    prepare(deployment)
    assert run("activity", deployment).returncode == 0
    result = exercise_rollback(deployment)
    assert (result.returncode, result.stderr.split(":", 1)[0]) == (65, "rollback_post_update_activity")
    assert not (deployment / "commands").exists()
    assert not (deployment / ".spaceworks-rollback-active").exists()


def test_late_activity_restarts_the_current_release_and_records_the_abort(deployment):
    prepare(deployment)
    record_checkpoint(deployment)
    result = exercise_rollback(deployment, change="late")
    assert (result.returncode, result.stderr.split(":", 1)[0]) == (65, "rollback_post_update_activity")
    assert (deployment / "commands").read_text().splitlines() == [
        "compare", "db verify", f"{NEW} stop backend worker beat live",
        "compare", f"{NEW} start backend worker beat live", "ready", "edges",
    ]
    assert (deployment / ".spaceworks-version").read_text().strip() == NEW
    assert not (deployment / ".spaceworks-rollback-active").exists()
    log = (deployment / "deployment.log").read_text().strip().split(" ", 1)[1]
    assert log == f"rollback_aborted {NEW} -> {OLD} backups/{DUMP}"
    assert run("verify", deployment).stdout.split()[-2:] == ["prepared", "checkpoint"]


@pytest.mark.parametrize("fail_start", [False, True])
def test_clean_legacy_rollback_and_resume(deployment, fail_start):
    prepare(deployment)
    record_checkpoint(deployment)
    result = exercise_rollback(deployment, fail_start=fail_start)
    if fail_start:
        assert (result.returncode, result.stderr.strip()) == (
            1, "The restored release failed to start. Writers remain stopped.",
        )
        assert (deployment / ".spaceworks-rollback-active").is_file()
        assert run("verify", deployment).stdout.split()[-2:] == ["restored", "checkpoint"]
        result = exercise_rollback(deployment)
    assert result.returncode == 0, result.stderr
    assert (deployment / ".spaceworks-version").read_text().strip() == OLD
    assert not (deployment / ".spaceworks-rollback-active").exists()
    commands = (deployment / "commands").read_text().splitlines()
    assert commands.count("db restore") == 1 and commands.count("compare") == 2
    assert commands.index("restore host") < commands.index("rotate")
    assert commands.index("rotate") < next(i for i, command in enumerate(commands) if " up " in command)
    assert [line.split()[1] for line in (deployment / "deployment.log").read_text().splitlines()] == [
        "rollback_restoring", "rollback_restored", "rollback_complete",
    ]

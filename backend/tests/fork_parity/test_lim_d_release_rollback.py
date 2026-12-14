"""Release rollback refuses unsafe input and durably records the restored version."""

import hashlib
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


def exercise_rollback(deployment, *, accept=False, resolution="", fail_start=False, fail_replay=False):
    tools = SCRIPT.parent
    (deployment / "update-tools").mkdir(exist_ok=True)
    (deployment / "ops").mkdir(exist_ok=True)
    (deployment / "ops/database-pointer.env").touch()
    (deployment / "docker-compose.prod.yml").write_text("x-spaceworks-host-orchestration: {}\n")
    (deployment / "probe.json").write_text(json.dumps({
        "schema": 1, "backup": DUMP, "authority": [], "reconciliation": [
            {"table": "payments_refund", "id": 17, "status": "open", "row": {"provider": "re_private"}},
            {"table": "payments_payment", "id": 17, "status": "open", "row": None},
        ],
    }))
    shell = r"""
    set -euo pipefail
    ROOT="$1" tools="$2" cli="$3" SPACEWORKS_REPOSITORY="$4"
    ACCEPT_POST_UPDATE_LOSS="$5" RECONCILIATION_FILE="$6" FAIL_START="$7"
    OPS_DIR="$ROOT/ops" HOST_STATE_DIR="$ROOT/state"
    FAIL_REPLAY="$8"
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
      if [[ "$1" == compare ]]; then
        if [[ -e "$ROOT/.spaceworks-rollback-active" ]]; then
          cat "$ROOT/probe.json"
        else
          printf '{"schema":1,"backup":"%s","authority":[],"reconciliation":[]}\n' "$backup_name"
        fi
      elif [[ "$1" == reconcile ]]; then
        [[ "$FAIL_REPLAY" != 1 ]] || return 1
        printf '%s\n' "$6"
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
         str(int(accept)), str(resolution), str(int(fail_start)), str(int(fail_replay))],
        capture_output=True, text=True, check=False, timeout=15,
    )


def test_declining_the_first_post_fence_loss_report_restarts_current_release(deployment):
    prepare(deployment)
    result = exercise_rollback(deployment)
    assert (result.returncode, result.stderr.split(":", 1)[0]) == (65, "rollback_post_update_loss")
    assert (deployment / "commands").read_text().splitlines() == [
        "compare", "db verify", f"{NEW} stop backend worker beat live",
        "compare", f"{NEW} start backend worker beat live", "ready", "edges",
    ]
    assert (deployment / ".spaceworks-version").read_text().strip() == NEW
    assert not (deployment / ".spaceworks-rollback-active").exists()
    assert not (deployment / "backups" / LOSS).exists()
    log = (deployment / "deployment.log").read_text().strip().split(" ", 1)[1]
    assert log == f"rollback_aborted {NEW} -> {OLD} backups/{DUMP}"
    assert run("verify", deployment).stdout.split()[-1] == "prepared"


def test_money_fence_resumes_from_a_complete_audited_receipt_after_restart_failure(deployment):
    prepare(deployment)
    first = exercise_rollback(deployment, accept=True)
    assert first.returncode == 1 and first.stderr.splitlines()[-1].startswith("rollback_reconciliation_required:")
    assert "--rollback --complete-reconciliation " in first.stderr
    assert "re_private" not in first.stdout + first.stderr
    assert " up " not in (deployment / "commands").read_text()
    assert (deployment / ".spaceworks-rollback-active").is_file()
    assert (deployment / ".spaceworks-version").read_text().strip() == NEW
    assert_refused(run("complete", deployment))

    report = deployment / "backups" / LOSS
    sealed = report.read_bytes()
    digest = hashlib.sha256(sealed).hexdigest()
    resolution = deployment / "resolution.json"
    entries = [
        {"table": "payments_refund", "id": 17, "reference": "Bank statement item 4"},
        {"table": "payments_payment", "id": 17, "reference": "Ledger correction 8"},
    ]
    body = {"schema": 1, "backup": DUMP, "report_sha256": digest, "items": entries}
    for invalid in (
        {**body, "items": entries[:1]}, {**body, "items": entries * 2}, {**body, "report_sha256": "0" * 64},
    ):
        resolution.write_text(json.dumps(invalid))
        refusal = exercise_rollback(deployment, resolution=resolution)
        assert (refusal.returncode, refusal.stderr.split(":", 1)[0]) == (1, "rollback_reconciliation_unverified")
        assert " up " not in (deployment / "commands").read_text()
        assert (deployment / ".spaceworks-rollback-active").is_file()

    resolution.write_text(json.dumps(body))
    failed_replay = exercise_rollback(deployment, resolution=resolution, fail_replay=True)
    assert (failed_replay.returncode, failed_replay.stderr.split(":", 1)[0]) == (
        1, "rollback_reconciliation_unverified",
    )
    assert " up " not in (deployment / "commands").read_text()
    assert_refused(run("complete", deployment))
    assert (deployment / ".spaceworks-rollback-active").is_file()

    failed_start = exercise_rollback(deployment, resolution=resolution, fail_start=True)
    assert (failed_start.returncode, failed_start.stderr.strip()) == (
        1, "The restored release failed to start. Writers remain stopped.",
    )
    record = json.loads((deployment / ".spaceworks-rollback.json").read_text())
    assert record["phase"] == "restored"
    assert record["reconciliation_receipt"]["resolution"] == body
    assert record["reconciliation_receipt"]["operator_uid"] == os.getuid()
    resolution.unlink()

    resumed = exercise_rollback(deployment)
    assert resumed.returncode == 0, resumed.stderr
    assert not (deployment / ".spaceworks-rollback-active").exists()
    assert (deployment / ".spaceworks-version").read_text().strip() == OLD
    assert report.read_bytes() == sealed
    commands = (deployment / "commands").read_text().splitlines()
    assert commands.count("db restore") == 1 and commands.count("compare") == 2
    assert commands.count("reconcile") == 3
    assert commands.index("reconcile") < next(index for index, cmd in enumerate(commands) if " up " in cmd)
    log = (deployment / "deployment.log").read_text().splitlines()
    assert [line.split()[1] for line in log] == [
        "rollback_restoring", "rollback_restored", "rollback_reconciled", "rollback_complete",
    ]
    assert log[2].endswith(f"report_sha256={digest} operator_uid={os.getuid()}")

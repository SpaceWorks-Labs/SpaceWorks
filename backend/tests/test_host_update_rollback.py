"""A failed update starts the old release only when no migration ran; nothing restores the database itself."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
BASH = shutil.which("bash")
OLD = "0.9.2-main.1.aaaaaaaaaaaa"
pytestmark = pytest.mark.skipif(not BASH, reason="requires Bash")


def rollback(tmp_path, *, proof=True, readiness=True, tag=OLD, after="100|100"):
    log = tmp_path / "commands"
    helper = tmp_path / "update-rollback.sh"
    shutil.copyfile(ROOT / "scripts/update-rollback.sh", helper)
    result = subprocess.run([BASH, "-c", '''set -euo pipefail
say() { printf '%s\n' "$*"; }
warn() { printf '%s\n' "$*" >&2; }
compose() { printf '%s\n' "$*" >> "$LOG"; }
rollback_state_run() { printf '%s\r\n' "$AFTER"; }
write_update_journal() { printf 'journal %s\n' "$1" >> "$LOG"; }
restore_previous_host_files() { printf 'old-files %s\n' "$1" >> "$LOG"; [[ "$PROOF" == 1 ]] || exit 1; }
start_update_runtime() { printf 'start %s\n' "$MAKERSPACE_IMAGE_TAG" >> "$LOG"; }
SPACEWORKS_REPOSITORY=Owner/Repo SPACEWORKS_PRIVILEGED_TARGET_NAME=db SPACEWORKS_PRIVILEGED_TARGET_OID=1 SPACEWORKS_PRIVILEGED_TARGET_UUID=u
version=0.9.3-main.2.bbbbbbbbbbbb
printf '100|100\n' > "$ROOT/.spaceworks-update-migrations"
refresh_update_proxy_edges() { printf 'edges\n' >> "$LOG"; }
wait_for_backend() { [[ "$READY" == 1 ]]; }
cleanup_run_once_jobs() { printf 'cleanup\n' >> "$LOG"; }
COMPOSE=(compose)
APP_SERVICE=backend
WORKER_SERVICES=(worker beat live)
IMAGE_SERVICES=(orchestration-init migrate orchestration-ready backend live worker beat frontend)
ROLLBACK_SERVICES=(backend live worker beat frontend)
VERSION_FILE="$ROOT/.spaceworks-version"
backup_name=pre-update-fixture.sql.gz
MAKERSPACE_BACKEND_IMAGE=example/backend
source "$HELPER"
rollback_application_images
'''], env={**os.environ, "ROOT": tmp_path.as_posix(), "LOG": log.as_posix(),
            "HELPER": helper.as_posix(), "previous_version": tag,
            "PROOF": "1" if proof else "0", "READY": "1" if readiness else "0", "AFTER": after},
        capture_output=True, text=True, timeout=10)
    return result, log.read_text() if log.exists() else ""


def test_with_no_migration_run_the_old_release_comes_back_from_its_old_files(tmp_path):
    result, log = rollback(tmp_path)
    assert result.returncode == 0, result.stderr
    assert log.index("stop backend") < log.index("old-files stay") < log.index(f"start {OLD}")
    assert "Rollback complete" in result.stdout and f"rolling application containers back to {OLD}" in result.stdout
    assert "pg_restore" not in log and "backup_control" not in log and "update_control" not in log
    assert (tmp_path / ".spaceworks-version").read_text().strip() == OLD


@pytest.mark.parametrize("after", ["101|101", "unreadable"])
def test_a_changed_or_unreadable_database_never_gets_the_old_release(tmp_path, after):
    result, log = rollback(tmp_path, after=after)
    assert result.returncode == 1
    assert log == "stop backend worker beat live migrate\n"
    assert "The site stays closed" in result.stdout
    command = result.stdout.splitlines()[-1].strip()
    assert command.startswith("curl -fsSL https://github.com/Owner/Repo/releases/latest/download/install.sh | ")
    assert "SPACEWORKS_VERSION=0.9.3-main.2.bbbbbbbbbbbb SPACEWORKS_DIR=" in command and "update.sh" not in command
    assert not (tmp_path / ".spaceworks-version").exists()


def test_old_files_that_cannot_come_back_keep_the_site_closed(tmp_path):
    marker = tmp_path / ".spaceworks-version"
    marker.write_text("prior-marker\n")
    result, log = rollback(tmp_path, proof=False)
    assert result.returncode == 1
    assert "start " not in log and log.endswith("stop backend worker beat live\n")
    assert marker.read_text() == "prior-marker\n"


def test_failed_readiness_never_records_successful_rollback_version(tmp_path):
    result, log = rollback(tmp_path, readiness=False)
    assert "could not be started again" in result.stdout
    assert "install.sh | SPACEWORKS_VERSION=" in result.stdout and "update.sh --version" not in result.stdout
    assert not (tmp_path / ".spaceworks-version").exists()
    assert "cleanup" not in log


@pytest.mark.parametrize("tag", ["0.9.2-beta.1.aaaaaaaaaaaa", "latest", "0.9.2-main.1.bad", ""])
def test_unproven_previous_tag_cannot_start_any_service(tmp_path, tag):
    result, log = rollback(tmp_path, tag=tag)
    assert result.returncode == 1
    assert log == "stop backend worker beat live migrate\n"
    assert "previous release is unknown" in result.stdout
    assert "backups/pre-update-fixture.sql.gz" in result.stdout
    assert "bash scripts/update.sh --rollback" in result.stdout
    assert not (tmp_path / ".spaceworks-version").exists()

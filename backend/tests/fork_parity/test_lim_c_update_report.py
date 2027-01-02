"""The detached updater prints the repair summary before removing migration logs."""

from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[3]
CLEANUP = ROOT / "scripts/cleanup-run-once.sh"
BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(not BASH or not CLEANUP.is_file(), reason="requires Bash and the host checkout")


def test_reports_repairs_before_cleaning_completed_jobs(tmp_path):
    (tmp_path / "compose-deployment.sh").write_text(
        'deployment_services() { RUN_ONCE_SERVICES=(migrate); }\n', encoding="utf-8",
    )
    result = subprocess.run([BASH, "-c", r'''
        set -euo pipefail
        source "$1"
        UPDATE_SCRIPT_DIR="$2" COMPOSE=(mock_compose)
        docker() { [[ "$1" == inspect ]] && printf 'exited 0\n'; }
        mock_compose() {
          case "$*" in
            'ps -a -q migrate') printf 'migrate-container\n' ;;
            'logs --no-color --no-log-prefix migrate')
              printf '%s\n' 'Unrelated container output' \
                '  [3/9]  Applying events.0043...SpaceWorks pre-1.0 repair: cancelled a place' \
                'SpaceWorks pre-1.0 repair: restored schema' ' OK' ;;
            'rm -f -s migrate') printf 'removed migrate\n' ;;
            *) return 8 ;;
          esac
        }
        cleanup_run_once_jobs report-migration-repairs
    ''', "bash", str(CLEANUP), str(tmp_path)], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    # migrate prints "Applying <name>..." without a new line, so a migration's own line follows it.
    assert result.stdout.splitlines() == ["SpaceWorks pre-1.0 repair: cancelled a place",
                                          "SpaceWorks pre-1.0 repair: restored schema", "removed migrate"]
    assert result.stderr == ""

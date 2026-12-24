"""Setup and updates make this server's restore key pair once, and never replace one (decision 2248)."""

import os
from pathlib import Path
import shutil
import stat
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[4]
BASH = shutil.which("bash")
PUBLIC = "age1" + "q" * 58
PRIVATE = "AGE-SECRET-KEY-" + "1TESTONLY" * 6
IN_CONTAINER = "/run/spaceworks-restore-key/identity.txt"
pytestmark = pytest.mark.skipif(not BASH, reason="requires Bash")

# docker runs the real in-container program with /ops moved to the test folder; age-keygen, chown and sync are fakes.
HARNESS = r'''set -euo pipefail
die() { echo "$*" >&2; exit 1; }
rand_key() { printf '%050d' 7; }
refresh_compose_config() { echo refreshed; }
docker() {
  printf '%s\n' "$*" >> "$ROOT/docker-calls"
  [[ "$FAIL" != docker ]] || return 1
  sed "s#/ops/#$OPS_HOST_DIR/#g" | PATH="$FAKES:$PATH" sh -s
}
HOST_CONFIG_IMAGE=fixture; OPS_HOST_DIR="$ROOT/ops"
source "$REPO/scripts/compose-deployment.sh"
source "$REPO/scripts/installer/setup-state.sh"
ensure_restore_key ${MODE:+"$MODE"}
'''


def make(root, settings=None, *, mode="", fail="", public=PUBLIC, refusal=""):
    fakes = root / "fakes"
    fakes.mkdir(exist_ok=True)
    (root / "ops").mkdir(exist_ok=True)
    for name, body in {
        "age-keygen": (f'echo "{refusal}" >&2; exit 1; ' if refusal else "") + f'if [ "$1" = -o ]; then echo "{PRIVATE}" > "$2"; echo "Public key: x" >&2; else echo "{public}"; fi',
        "chown": 'echo "$*" >> "$ROOT/chown-calls"',
        "sync": ":",
    }.items():
        (fakes / name).write_text(f"#!/bin/sh\n{body}\n", newline="\n")
        (fakes / name).chmod(0o755)
    if settings is not None:
        (root / ".env").write_text(settings, newline="\n")
    return subprocess.run(
        [BASH, "-c", HARNESS], cwd=root, capture_output=True, text=True, timeout=60,
        env={**os.environ, "ROOT": root.as_posix(), "REPO": ROOT.as_posix(), "MODE": mode, "FAIL": fail,
             "FAKES": subprocess.run([BASH, "-c", "pwd"], cwd=fakes, capture_output=True, text=True).stdout.strip()})


def saved(root):
    return (root / ".env").read_text()


def test_a_missing_pair_is_made_once_and_never_printed(tmp_path):
    first = make(tmp_path, "SECRET_KEY='existing'\n")
    assert first.returncode == 0, first.stderr
    assert first.stdout == "refreshed\n"
    assert saved(tmp_path) == (f"SECRET_KEY='existing'\nTENANT_MIGRATION_AGE_RECIPIENT={PUBLIC}\n"
                               f"TENANT_MIGRATION_AGE_IDENTITY_FILE={IN_CONTAINER}\n")
    key = tmp_path / "ops/restore-key/identity.txt"
    assert key.read_text().strip() == PRIVATE
    assert PRIVATE not in first.stdout + first.stderr + saved(tmp_path) + (tmp_path / "docker-calls").read_text()
    if os.name != "nt":
        assert stat.S_IMODE(key.stat().st_mode) == 0o440
        assert stat.S_IMODE(key.parent.stat().st_mode) == 0o750
    assert (tmp_path / "chown-calls").read_text().startswith("0:10001 ")
    before = saved(tmp_path)
    again = make(tmp_path)
    assert (again.returncode, again.stdout, again.stderr, saved(tmp_path)) == (0, "", "", before)
    assert len((tmp_path / "docker-calls").read_text().splitlines()) == 1


def test_an_update_does_not_refresh_the_containers_by_itself(tmp_path):
    result = make(tmp_path, "", mode="no-refresh")
    assert result.returncode == 0, result.stderr
    assert result.stdout == "" and f"TENANT_MIGRATION_AGE_RECIPIENT={PUBLIC}" in saved(tmp_path)


def test_a_key_file_left_by_an_interrupted_run_is_used_not_replaced(tmp_path):
    (tmp_path / "ops/restore-key").mkdir(parents=True)
    key = tmp_path / "ops/restore-key/identity.txt"
    key.write_text("AGE-SECRET-KEY-EARLIER\n")
    result = make(tmp_path, "")
    assert result.returncode == 0, result.stderr
    assert key.read_text() == "AGE-SECRET-KEY-EARLIER\n"
    assert PUBLIC in saved(tmp_path)


@pytest.mark.parametrize(("existing", "message"), [
    ("TENANT_MIGRATION_AGE_RECIPIENT=age1mine\nTENANT_MIGRATION_AGE_IDENTITY_FILE=/etc/my.key\n", "were kept as they are"),
    ("TENANT_MIGRATION_AGE_RECIPIENT=age1mine\n", "so no key was made"),
    (f"TENANT_MIGRATION_AGE_IDENTITY_FILE={IN_CONTAINER}\n", "so no key was made"),
])
def test_the_operators_own_settings_are_never_replaced(tmp_path, existing, message):
    result = make(tmp_path, existing)
    assert result.returncode == 0 and message in result.stderr
    assert saved(tmp_path) == existing
    assert not (tmp_path / "docker-calls").exists()


@pytest.mark.parametrize("broken", [{"fail": "docker"}, {"public": "not-a-key"}])
def test_a_failure_leaves_the_settings_as_they_were(tmp_path, broken):
    result = make(tmp_path, "SECRET_KEY='existing'\n", **broken)
    assert result.returncode != 0
    assert saved(tmp_path) == "SECRET_KEY='existing'\n"


def test_a_failure_of_the_key_tool_is_shown(tmp_path):
    result = make(tmp_path, "SECRET_KEY='existing'\n", refusal="no space left on device")
    assert result.returncode != 0
    assert "The restore key could not be made: no space left on device" in result.stderr
    assert not (tmp_path / "ops/restore-key/identity.txt").exists()
    assert "Public key" not in make(tmp_path, "").stderr


def test_setup_updates_and_the_first_1_0_update_all_make_the_key():
    assert "ensure_restore_key ||" in (ROOT / "setup.sh").read_text(encoding="utf-8")
    update = (ROOT / "scripts/update.sh").read_text(encoding="utf-8")
    assert update.index("ensure_restore_key no-refresh") < update.index("refresh_compose_config\n")
    assert "ensure_restore_key ||" in (ROOT / "scripts/installer/pre-h1.sh").read_text(encoding="utf-8")


def test_the_last_page_of_setup_names_each_key_file_and_how_to_check_the_copy(tmp_path):
    page = subprocess.run(
        [BASH, "-c", 'set -euo pipefail; source "$REPO/scripts/compose-deployment.sh"; '
                     'source "$REPO/scripts/setup-write-environment.sh"; ROOT=/srv/space; print_key_backup_notice /mnt/ops'],
        cwd=tmp_path, capture_output=True, text=True, timeout=30, env={**os.environ, "REPO": ROOT.as_posix(), "ROOT": ROOT.as_posix()})
    assert page.returncode == 0, page.stderr
    files = ["/mnt/ops/work/age-identity.txt", "/mnt/ops/restore-key/identity.txt", "/srv/space/.env"]
    lines = [line.strip() for line in page.stdout.splitlines()]
    assert all(name in lines for name in files)
    assert "sudo sha256sum " + " ".join(f'"{name}"' for name in files) in page.stdout
    assert "opens the backups of the whole server" in page.stdout and "opens the backups of one space" in page.stdout
    assert 'print_key_backup_notice "$(deployment_value SPACEWORKS_OPS_HOST_DIR)"' in (
        ROOT / "setup.sh").read_text(encoding="utf-8")

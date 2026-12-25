"""An install that stops at any point goes on at the next run, or names the one next command.

Three tables, each "stop there, run again": the journal and the copy, setup's own steps (killed for
real, before and after each step), and the whole installer (Linux only).
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[4]
BASH = shutil.which("bash")
RELEASE, NEWER = "1.0.0-main.7.aaaaaaaaaaaa", "1.0.0-main.8.bbbbbbbbbbbb"
REPOSITORY = "SpaceWorks-Labs/SpaceWorks"
FILES = {"setup.sh": "#!/bin/bash\necho the whole script\n", "scripts/update.sh": "#!/bin/bash\necho update\n"}


def state(root, action, *options, release=RELEASE, repository=REPOSITORY):
    return subprocess.run([sys.executable, str(ROOT / "scripts/installer/state.py"), action, "--root", str(root),
                           "--repository", repository, "--release", release, *map(str, options)],
                          capture_output=True, text=True, timeout=60)


def secure(path):
    subprocess.run([sys.executable, str(ROOT / "scripts/installer/private_files.py"), "secure", str(path)], check=True, timeout=30)


def release_folder(folder, release=RELEASE):
    for name, text in FILES.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, newline="\n")
    (folder / ".spaceworks-release.json").write_text(json.dumps({
        "schema_version": 1, "repository": REPOSITORY, "release": release,
        "commit": release.rsplit(".", 1)[1] + "0" * 28, "archive_sha256": "c" * 64}))
    (folder / ".spaceworks-answers").write_text("ADMINPASS=private-test-password\n")
    secure(folder / ".spaceworks-answers")
    return folder


@pytest.fixture
def folders(tmp_path):
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir(); target.mkdir()
    release_folder(source)
    assert state(target, "prepare", "--source", source).returncode == 0
    return source, target


def copied(source, target, phase):
    shutil.copytree(source, target, dirs_exist_ok=True)
    secure(target / ".spaceworks-answers")
    assert state(target, "phase", "--phase", phase).returncode == 0


# Stopped: after the journal, half-way through a file, half-way through the answers, before the copy was recorded.
@pytest.mark.parametrize("stop", ["journal written", "half a file", "an empty file", "half the answers", "all copied"])
def test_a_stopped_copy_is_made_again_from_the_verified_release(folders, stop):
    source, target = folders
    if stop == "all copied":
        shutil.copytree(source, target, dirs_exist_ok=True)
        secure(target / ".spaceworks-answers")
    elif stop == "half the answers":
        (target / ".spaceworks-answers").write_text("ADMINP")
    elif stop != "journal written":
        (target / "setup.sh").write_text("" if stop == "an empty file" else FILES["setup.sh"][:20], newline="\n")
    result = state(target, "recover-copy", "--source", source)
    assert result.returncode == 0, result.stderr
    # What install-finish.sh does next while the phase is "copying".
    for action, options in (("status", ()), ("validate-source", ("--source", source)), ("restore-answers", ())):
        assert state(target, action, *options).returncode == 0
    copied(source, target, "copied")
    assert state(target, "validate").returncode == 0
    assert (target / "setup.sh").read_text() == FILES["setup.sh"]


def test_a_file_that_is_gone_later_is_put_back_but_an_edited_one_is_refused_by_name(folders):
    source, target = folders
    copied(source, target, "copied")
    (target / "scripts/update.sh").unlink()
    assert state(target, "recover-copy", "--source", source).returncode == 0
    assert (target / "scripts/update.sh").read_text() == FILES["scripts/update.sh"]
    (target / "setup.sh").write_text("somebody's edit")
    result = state(target, "recover-copy", "--source", source)
    assert result.returncode == 1 and "setup.sh is not the file of release" in result.stderr and "--resume" in result.stderr
    assert (target / "setup.sh").read_text() == "somebody's edit"


@pytest.mark.parametrize("phase", ["copied", "environment"])
def test_files_a_power_cut_emptied_are_put_back_without_the_owner(folders, phase):
    source, target = folders
    copied(source, target, phase)
    names = ("setup.sh", "scripts/update.sh", ".spaceworks-answers")
    for name in names:
        (target / name).write_text("")
    result = state(target, "recover-copy", "--source", source)
    assert result.returncode == 0, result.stderr
    assert all((target / name).read_bytes() == (source / name).read_bytes() for name in names)
    assert not list(target.rglob("*.new"))


def test_a_copy_with_a_file_missing_is_never_called_done(folders):
    source, target = folders
    missing, *present = FILES
    for name in present:
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / name, target / name)
    result = state(target, "phase", "--phase", "copied")
    assert result.returncode == 1 and missing in result.stderr
    assert json.loads((target / ".spaceworks-install.json").read_text())["phase"] == "copying"


def test_every_edited_file_is_named_at_once_and_kept(folders):
    source, target = folders
    copied(source, target, "copied")
    for name in FILES:
        (target / name).write_text("somebody's edit")
    result = state(target, "recover-copy", "--source", source)
    assert result.returncode == 1 and all(name in result.stderr for name in FILES)
    assert all((target / name).read_text() == "somebody's edit" for name in FILES)


def test_answers_setup_removed_are_missed_only_before_it_is_configured(folders):
    source, target = folders
    copied(source, target, "environment")
    (target / ".spaceworks-answers").rename(target / "kept")
    assert ".spaceworks-answers is missing" in state(target, "validate").stderr
    (target / "kept").rename(target / ".spaceworks-answers")
    assert state(target, "phase", "--phase", "configured").returncode == 0
    (target / ".spaceworks-answers").unlink()
    assert state(target, "validate").returncode == 0


def test_a_newer_release_names_the_command_that_continues_the_unfinished_one(folders):
    source, target = folders
    result = state(target, "recover-copy", "--source", source, release=NEWER)
    command = f"SPACEWORKS_VERSION={RELEASE} SPACEWORKS_DIR="
    assert result.returncode == 1 and command in result.stderr and "sh -s -- --resume" in result.stderr
    assert result.stderr.startswith("The unfinished install was not continued. This folder holds an unfinished install of release")
    assert command in state(target, "resume-command", release=NEWER).stdout
    assert "private-test-password" not in result.stderr
    marker = target / ".spaceworks-install.json"
    marker.write_text(marker.read_text().replace(RELEASE, "$(touch pwned)"))
    assert state(target, "resume-command").returncode == 1 and "$(" not in state(target, "resume-command").stdout


@pytest.mark.parametrize(("owner", "sudo_user", "said"), [(0, "operator", True), (0, "", False), (1000, "operator", False)])
def test_an_install_that_sudo_began_is_continued_with_sudo(folders, owner, sudo_user, said):
    _, target = folders
    marker = target / ".spaceworks-install.json"
    marker.write_text(json.dumps({**json.loads(marker.read_text()), "owner": owner}))
    program = "import os, runpy, sys; os.getuid = lambda: 0; sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')"
    if os.name != "nt":  # Only the ownership rule for root is stood in for; the file is the runner's.
        program = program.replace("os.getuid = lambda: 0", "os.getuid = lambda real=os.getuid: 0 if sys._getframe(1).f_code.co_name == 'resume_command' else real()")
    result = subprocess.run([sys.executable, "-c", program, str(ROOT / "scripts/installer/state.py"), "resume-command",
                             "--root", str(target), "--repository", REPOSITORY, "--release", RELEASE],
                            env={**os.environ, "SUDO_USER": sudo_user, "PYTHONPATH": str(ROOT / "scripts/installer")},
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert (f"| sudo env SPACEWORKS_VERSION={RELEASE} " in result.stdout) is said
    assert f"SPACEWORKS_VERSION={RELEASE} SPACEWORKS_DIR=" in result.stdout


def test_a_free_profile_is_continued_as_free_and_ends_when_it_is_prepared(folders):
    _, target = folders
    marker = target / ".spaceworks-install.json"
    journal = json.loads(marker.read_text())
    marker.write_text(json.dumps({**journal, "profile": "free"}))
    assert state(target, "resume-command").stdout.rstrip().endswith(" --profile free")
    marker.write_text(json.dumps({**journal, "profile": "free", "phase": "complete"}))
    assert state(target, "resume-command").stdout.strip() == ""
    # A full install that stopped between its last step and the version marker is still continued.
    marker.write_text(json.dumps({**journal, "phase": "complete"}))
    assert "--resume" in state(target, "resume-command").stdout


def test_a_damaged_journal_never_says_to_move_the_folder(folders):
    _, target = folders
    marker = target / ".spaceworks-install.json"
    marker.write_text(json.dumps({**json.loads(marker.read_text()), "schema_version": 9}))
    result = state(target, "resume-command")
    assert result.returncode == 1 and "Keep this folder" in result.stderr and "aside" not in result.stderr


# Every place a first run of setup can stop, in order; "done" is after the effect was saved.
STEPS = ["settings half-written", "settings", "checkpoint environment", "checkpoint environment done", "outside checks",
         "restore key", "restore key done", "checkpoint environment", "checkpoint environment done", "pull", "up",
         "platform key half-written", "platform key", "checkpoint services", "checkpoint services done", "up",
         "signing key", "checkpoint services", "checkpoint services done", "up", "completion", "retention",
         "first account", "areas", "checkpoint configured", "checkpoint configured done", "last page",
         "checkpoint complete", "checkpoint complete done"]
STUBS = {
    "scripts/installer/outside-checks.sh": "run_outside_checks() { step 'outside checks'; }\n",
    "scripts/installer/completion.sh": "verify_full_host_completion() { step completion; }\n",
    "scripts/installer/retention-schedule.sh": "configure_retention_maintenance() { step retention; }\n",
    "scripts/update-proxy-edges.sh": "refresh_update_proxy_edges() { :; }\n",
}
HARNESS = r"""set -euo pipefail
export ROOT=$PWD SETUP_PID=$$
SPACEWORKS_REPOSITORY=SpaceWorks-Labs/SpaceWorks; HTTPS_MODE=1; STORAGE=1; BUILD_FROM_SOURCE=0; APP_SERVICE=backend; COMPOSE=(compose)
STRIPE_SECRET_KEY=''; GEN_PASS=0; ADMINUSER=owner; MS_SUBDOMAIN=space; WEBHOST=localhost; SPACEWORKS_INSTALL_REPOSITORY_PINNED=1
# The log is this run's step counter, because some steps run in a subshell.
step() {
  echo "$1" >> "$LOG"
  [[ "$(wc -l < "$LOG")" -ne "$KILL_AT" ]] || kill -KILL "$SETUP_PID" $$ "$BASHPID"
}
export -f step
die() { echo "$*" >&2; exit 1; }
say() { :; }; warn() { :; }
for file in compose-deployment.sh setup-write-environment.sh installer/setup-state.sh; do source "$REPO/scripts/$file"; done
eval "saved_$(declare -f checkpoint_install)"
checkpoint_install() { step "checkpoint $1"; saved_checkpoint_install "$1"; step "checkpoint $1 done"; }
prepare_setup_proxy() { :; }; prepare_compose_wrapper() { :; }; deployment_services() { :; }; refresh_compose_config() { :; }
install_producer_capability() { :; }; qualify_setup_storage() { :; }; ensure_station_pepper() { :; }
configure_setup_instance() { step 'first account'; }; configure_setup_domain() { :; }; configure_setup_identity_provider() { :; }
cleanup_run_once_jobs() { :; }; setup_areas_json() { echo '{}'; }; print_key_backup_notice() { step 'last page'; }
ensure_restore_key() {
  step 'restore key'
  env_file_update "$ROOT/.env" "TENANT_MIGRATION_AGE_RECIPIENT=age1test" || return
  step 'restore key done'
}
# The real in-container program runs with these fakes.
age-keygen() {
  [[ "$1" == -o ]] || { grep -q '^whole-key-' "$2" && echo "$PUBLIC"; return; }
  printf half > "$2"; step 'platform key half-written'; echo "whole-key-$RANDOM$RANDOM" > "$2"; step 'platform key'
}
sync() { :; }
export -f age-keygen sync
compose() {
  case "$*" in
    pull|'up -d') step "${1}" ;;
    'exec -T backend sh -c '*) bash -c "$6" sh "$ROOT/platform-key.txt" ;;
    'exec -T backend python -c '*encode_key*) printf 'private-half\npublic-half\n'; step 'signing key' ;;
    'exec -T backend python -c '*) ;;
    'run --rm --no-deps -T backend '*apply_setup_areas*) cat > /dev/null; step areas ;;
    *) echo "unexpected: $*" >&2; return 99 ;;
  esac
}
builder() {
  env_setting SECRET_KEY "first$RANDOM$RANDOM"; step 'settings half-written'
  env_setting PUBLIC_APP_BASE_URL http://localhost
}
FIRST_RUN=0
if [[ -f .env ]]; then [[ ! -f .spaceworks-answers ]] || FIRST_RUN=1; else FIRST_RUN=1; build_settings_file builder; step settings; fi
"""


def setup(folder, kill_at=0):
    """Run setup.sh from its first checkpoint to its end; KILL_AT ends it for real at that step."""
    log = folder.parent / "steps"
    log.unlink(missing_ok=True)
    text = (ROOT / "setup.sh").read_text(encoding="utf-8")
    stage = "checkpoint_install environment\n" + text.split("checkpoint_install environment\n", 1)[1]
    script = folder.parent / "setup-stage.sh"
    script.write_text(HARNESS + stage, encoding="utf-8", newline="\n")
    result = subprocess.run([BASH, script.as_posix()], cwd=folder, capture_output=True, text=True, timeout=120, env={
        **os.environ, "REPO": ROOT.as_posix(), "LOG": log.as_posix(), "KILL_AT": str(kill_at), "PUBLIC": "age1" + "q" * 58,
        "MAKERSPACE_IMAGE_TAG": RELEASE})
    return result, log.read_text().splitlines()


@pytest.fixture
def server(tmp_path):
    """An installed release at phase "copied": the journal binds two files, the helpers are the real ones."""
    folder = tmp_path / "server"
    folder.mkdir()
    release_folder(folder)
    assert state(folder, "create").returncode == 0
    (folder / "scripts/installer").mkdir()
    for name in ("state.py", "private_files.py"):
        shutil.copy(ROOT / "scripts/installer" / name, folder / "scripts/installer" / name)
    if os.name == "nt":  # Its access-list check starts PowerShell each time; the real one runs in the tests above.
        helper = folder / "scripts/installer/private_files.py"
        helper.write_text(helper.read_text(encoding="utf-8").split('if __name__ == "__main__":')[0] +
            "def check_private(path, directory=False): return path.lstat()\ndef make_private(path, directory=False): pass\n")
    for name, text in STUBS.items():
        (folder / name).write_text(text, newline="\n")
    return folder


def journal(folder, action):
    return subprocess.run([sys.executable, str(folder / "scripts/installer/state.py"), action, "--root", str(folder),
                           "--repository", REPOSITORY, "--release", RELEASE], capture_output=True, text=True, timeout=60)


@pytest.mark.skipif(not BASH, reason="requires Bash")
def test_the_table_lists_every_step_of_a_first_run(server):
    result, steps = setup(server)
    assert result.returncode == 0, result.stderr
    assert steps == STEPS
    assert journal(server, "status").stdout.strip() == "complete"


@pytest.mark.skipif(not BASH, reason="requires Bash")
@pytest.mark.parametrize("at", range(1, len(STEPS) + 1), ids=[f"{number}-{name}" for number, name in enumerate(STEPS, 1)])
def test_setup_killed_at_any_step_goes_on_at_the_next_run(server, at):
    stopped, steps = setup(server, kill_at=at)
    assert stopped.returncode != 0 and steps == STEPS[:at]
    settings, key = server / ".env", server / "platform-key.txt"
    before = settings.read_text().split("PUBLIC_APP_BASE_URL")[0] if settings.exists() else None
    key_before = key.read_text() if key.exists() else None
    assert (before is None) is (at == 1)
    resumed = journal(server, "validate")
    assert resumed.returncode == 0, resumed.stderr
    result, _ = setup(server)
    assert result.returncode == 0, result.stderr
    assert journal(server, "status").stdout.strip() == "complete"
    # Nothing that data is written under was made a second time.
    assert before is None or settings.read_text().startswith(before)
    assert key_before is None or key.read_text() == key_before
    text = settings.read_text()
    for name in ("SECRET_KEY", "BACKUP_AGE_RECIPIENT", "BACKUP_ARCHIVE_SIGNING_PRIVATE_KEY", "TENANT_MIGRATION_AGE_RECIPIENT"):
        assert text.count(f"{name}=") == 1
    assert not list(server.glob(".env.*")) and not list(server.glob("*.new")) and not list(server.glob(".*.new"))

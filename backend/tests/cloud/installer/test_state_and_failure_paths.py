"""Secret continuity, resumable install identity and fail-closed shell seams."""
import importlib.util
import json
import os
from fnmatch import fnmatchcase
from pathlib import Path
import shutil
import subprocess
import sys
import time

import pytest

from tests.cloud.installer.clean_environment import without_keys

ROOT = Path(__file__).resolve().parents[4]
BASH = shutil.which("bash")
VERSION = "0.9.2-main.2.bbbbbbbbbbbb"
REPOSITORY = "SpaceWorks-Labs/SpaceWorks"


def script(name):
    spec = importlib.util.spec_from_file_location("installer_test", ROOT / "scripts/installer" / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def state(root, action, *options):
    return subprocess.run([sys.executable, str(ROOT / "scripts/installer/state.py"), action, "--root", str(root),
                           "--repository", REPOSITORY, "--release", VERSION, *options],
                          capture_output=True, text=True, timeout=15)


def secure(path):
    """Private to its owner on every system: a mode on Linux, an access list on Windows."""
    subprocess.run([sys.executable, str(ROOT / "scripts/installer/private_files.py"), "secure", str(path)], check=True, timeout=30)
    return path


def installation(root):
    (root / "setup.sh").write_text("#!/bin/bash\necho selected\n")
    (root / ".spaceworks-release.json").write_text(json.dumps({"schema_version": 1, "repository": REPOSITORY, "release": VERSION,
        "commit": "b" * 40, "archive_sha256": "c" * 64}))
    (root / ".spaceworks-answers").write_text("ADMINPASS=private-test-password\n")
    secure(root / ".spaceworks-answers")


def settings(root, text):
    (root / ".env").write_text(text)
    return secure(root / ".env")


def test_resume_binds_files_owner_release_and_exact_private_settings(tmp_path):
    installation(tmp_path)
    assert state(tmp_path, "create").returncode == 0
    assert state(tmp_path, "validate").returncode == 0
    settings(tmp_path, "SECRET_KEY=private-key\n")
    assert state(tmp_path, "phase", "--phase", "environment").returncode == 0
    marker = json.loads((tmp_path / ".spaceworks-install.json").read_text())
    assert marker["commit"] == "b" * 40 and marker["archive_sha256"] == "c" * 64
    assert "private-test-password" not in json.dumps(marker)
    (tmp_path / ".env").write_text("SECRET_KEY=replaced\n")
    result = state(tmp_path, "validate")
    assert result.returncode == 1 and "replaced" not in result.stderr


@pytest.mark.parametrize("phase", ["environment", "services", "configured"])
def test_the_owner_may_correct_a_setting_but_never_a_key_between_two_runs(tmp_path, phase):
    installation(tmp_path)
    assert state(tmp_path, "create").returncode == 0
    first = "SECRET_KEY='first-key'\nPOSTGRES_PASSWORD=first\nEMAIL_HOST='typo.example.org'\n"
    path = settings(tmp_path, first)
    assert state(tmp_path, "phase", "--phase", phase).returncode == 0
    # Setup says "fix the setting named above in .env and run setup again", and adds settings itself.
    path.write_text(first.replace("typo", "mail") + "TENANT_MIGRATION_AGE_RECIPIENT=age1test\n")
    result = state(tmp_path, "validate")
    assert result.returncode == 0, result.stderr
    path.write_text(first.replace("'first-key'", "first-key"))
    assert state(tmp_path, "validate").returncode == 0
    for broken in (first.replace("first-key", "other-key"), first + "SECRET_KEY=other-key\n",
                   first.replace("POSTGRES_PASSWORD=first\n", "")):
        path.write_text(broken)
        result = state(tmp_path, "validate")
        assert result.returncode == 1 and "other-key" not in result.stderr


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes and links")
@pytest.mark.parametrize("fault", ["link", "readable by others", "missing", "another owner"])
def test_resume_still_refuses_a_settings_file_that_is_not_the_owners_private_file(tmp_path, monkeypatch, fault):
    installation(tmp_path)
    assert state(tmp_path, "create").returncode == 0
    path = settings(tmp_path, "SECRET_KEY=first\n")
    assert state(tmp_path, "phase", "--phase", "environment").returncode == 0
    if fault == "another owner":
        monkeypatch.syspath_prepend(str(ROOT / "scripts/installer"))
        monkeypatch.setattr(os, "getuid", lambda: path.stat().st_uid + 1)
        with pytest.raises(ValueError):
            script("state.py").validate(tmp_path, REPOSITORY, VERSION)
        return
    if fault == "link":
        path.rename(tmp_path / "elsewhere")
        path.symlink_to(tmp_path / "elsewhere")
    elif fault == "missing":
        path.unlink()
    else:
        path.chmod(0o644)
    assert state(tmp_path, "validate").returncode == 1


def test_a_leftover_from_an_interrupted_write_never_blocks_the_next_phase(tmp_path):
    installation(tmp_path)
    assert state(tmp_path, "create").returncode == 0
    (tmp_path / ".spaceworks-install.new").write_text("half")
    result = state(tmp_path, "phase", "--phase", "copied")
    assert result.returncode == 0, result.stderr
    assert json.loads((tmp_path / ".spaceworks-install.json").read_text())["phase"] == "copied"
    assert not list(tmp_path.glob(".spaceworks-install*.new"))


def test_resume_refuses_modified_release_without_overwriting_it(tmp_path):
    installation(tmp_path)
    assert state(tmp_path, "create").returncode == 0
    (tmp_path / "setup.sh").write_text("modified operator file")
    assert state(tmp_path, "validate").returncode == 1
    assert (tmp_path / "setup.sh").read_text() == "modified operator file"


def test_interrupted_copy_recovers_original_answers_before_environment_creation(tmp_path):
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir(); target.mkdir()
    installation(source)
    assert state(target, "prepare", "--source", str(source)).returncode == 0
    assert state(target, "validate").returncode == 0
    assert state(target, "restore-answers").returncode == 0
    assert (target / ".spaceworks-answers").read_bytes() == (source / ".spaceworks-answers").read_bytes()
    assert not (target / ".env").exists()
    (target / "setup.sh").write_text("unrelated partial file")
    assert state(target, "validate").returncode == 1
    assert (target / "setup.sh").read_text() == "unrelated partial file"


def test_retention_protects_current_ambiguous_and_symlinked_material(tmp_path):
    module = script("retention.py")
    backups = tmp_path / "backups"
    backups.mkdir()
    current = backups / "pre-update-20260101T000000Z-1.sql.gz"
    current.write_text("current")
    os.utime(current, (1, 1))
    result = subprocess.run([sys.executable, str(ROOT / "scripts/installer/retention.py"), "--root", str(tmp_path),
                             "--exclude", str(current)], capture_output=True, timeout=10)
    assert result.returncode == 0 and current.exists()
    (tmp_path / ".spaceworks-import-pending.json").write_text("ambiguous")
    result = subprocess.run([sys.executable, str(ROOT / "scripts/installer/retention.py"), "--root", str(tmp_path)],
                            capture_output=True, timeout=10)
    assert result.returncode == 0 and current.exists()
    if hasattr(os, "symlink") and os.name != "nt":
        link = backups / "host-config-20260101T000000Z-1"
        link.symlink_to(tmp_path)
        module.remove_owned(link, link.lstat().st_uid, time.time())
        assert link.is_symlink() and current.exists()


@pytest.mark.skipif(not hasattr(os, "geteuid") or getattr(os, "geteuid", lambda: -1)() != 0, reason="record metadata transport runs as root")
def test_record_snapshot_restores_exact_bytes_mode_ownership_and_extra_records(tmp_path, monkeypatch):
    module = script("record-snapshot.py")
    ops = tmp_path / "ops"
    ops.mkdir()
    record = ops / "compose-topology.json"
    record.write_bytes(b'{"original":true}\n')
    record.chmod(0o640)
    snapshot = tmp_path / "snapshot.json"
    original = record.stat()
    monkeypatch.setattr(sys, "argv", ["record-snapshot.py", "snapshot", str(ops), str(snapshot)])
    module.main()
    record.write_text("changed")
    record.chmod(0o600)
    (ops / "compose-topology-tls.json").write_text("extra")
    monkeypatch.setattr(sys, "argv", ["record-snapshot.py", "restore", str(ops), str(snapshot)])
    module.main()
    assert record.read_bytes() == b'{"original":true}\n'
    assert record.stat().st_mode == original.st_mode and record.stat().st_uid == original.st_uid
    assert record.stat().st_gid == original.st_gid and record.stat().st_mtime_ns == original.st_mtime_ns
    assert not (ops / "compose-topology-tls.json").exists()


@pytest.mark.skipif(not BASH, reason="requires Bash")
@pytest.mark.parametrize("ambient,saved,success", [("", "/custom/ops", True), ("/other/ops", "/custom/ops", False)])
def test_saved_state_paths_cannot_be_redirected_by_ambient_environment(tmp_path, ambient, saved, success):
    (tmp_path / ".env").write_text(f"SPACEWORKS_OPS_HOST_DIR='{saved}'\nSPACEWORKS_HOST_STATE_DIR='/custom/host'\n")
    result = subprocess.run([BASH, "-c", 'source "$HELPER"; resolve_host_paths; result=$?; [[ "$result" == 0 ]] || exit "$result"; printf "%s" "$OPS_DIR"'],
        env={**os.environ, "HELPER": (ROOT / "scripts/installer/host-paths.sh").as_posix(), "ROOT": tmp_path.as_posix(),
             "SPACEWORKS_OPS_HOST_DIR": ambient, "SPACEWORKS_HOST_STATE_DIR": ""}, capture_output=True, text=True, timeout=10)
    assert (result.returncode == 0) is success
    if success:
        assert result.stdout == saved


@pytest.mark.skipif(not BASH, reason="requires Bash")
def test_storage_proxy_has_large_part_limit_and_api_limit_stays_separate(tmp_path):
    result = subprocess.run([BASH, "-c", 'source "$HELPER"; write_proxy_nginx_config'],
        env={**os.environ, "HELPER": (ROOT / "scripts/setup-proxy-config.sh").as_posix(),
             "ROOT": tmp_path.as_posix(), "WEBHOST": "tools.example.org", "STORAGE": "1"},
        capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    api, storage = (tmp_path / "spaceworks-proxy.nginx.conf").read_text().split("server_name files.", 1)
    assert api.count("access_log off;") == 3
    assert api.count("error_log /dev/null;") == 3
    assert "access_log off;" in storage and "error_log /dev/null;" in storage
    assert "client_max_body_size 10m;" in api
    assert "proxy_set_header Host $http_host;" in api and "proxy_set_header Host $host;" not in api
    assert "client_max_body_size 20481m;" in storage and "client_max_body_size 10m;" not in storage
    assert "proxy_request_buffering off;" in storage
    assert "proxy_http_version 1.1;" in storage
    assert "proxy_send_timeout 3600s;" in storage and "proxy_read_timeout 3600s;" in storage


def test_all_restore_sql_paths_fail_fast_and_never_restore_ownership():
    # The pg_restore commands moved out of restore.sh into the shared database helpers.
    source = (ROOT / "scripts/restore-database-ops.sh").read_text()
    commands = [line for line in source.splitlines() if "pg_restore " in line]
    assert len(commands) == 3
    assert all("--exit-on-error" in line and "--no-owner" in line and "--no-acl" in line for line in commands)


@pytest.mark.skipif(not BASH, reason="requires Bash")
@pytest.mark.parametrize("helper", ["installer/setup-lock.sh", "update-lock.sh"])
def test_a_lock_held_by_another_users_live_process_is_never_stale(tmp_path, helper):
    lock = tmp_path / "lock"
    lock.mkdir()
    (lock / "pid").write_text("999999\n")
    script = '''set -uo pipefail
kill() { echo "bash: kill: (999999) - ${KILL_ERROR}" >&2; return 1; }
source "$HELPER"
lock_owner_alive 999999 && echo alive || echo gone
'''
    for error, expected in (("Operation not permitted", "alive"), ("No such process", "gone")):
        result = subprocess.run([BASH, "-c", script], capture_output=True, text=True, timeout=10, env={
            **os.environ, "KILL_ERROR": error, "ROOT": tmp_path.as_posix(),
            "HELPER": (ROOT / "scripts" / helper).as_posix()})
        assert result.stdout.strip() == expected, result.stderr
    for name in ("installer/setup-lock.sh", "update-lock.sh"):
        assert "lock_owner_alive \"$" in (ROOT / "scripts" / name).read_text()


@pytest.mark.skipif(not BASH or not Path("/proc/stat").exists() and os.name != "nt", reason="requires Bash and /proc/stat")
@pytest.mark.parametrize("take", ["installer/setup-lock.sh", "update-lock.sh"])
@pytest.mark.parametrize("started, expected", [("1", "taken"), ("$(date +%s)", "refused"), ("", "refused")])
def test_a_lock_from_before_the_last_server_start_is_stale_even_if_its_number_lives(tmp_path, take, started, expected):
    """After a power cut the number in the lock can belong to any new process (r5 F5)."""
    call = "acquire_setup_lock" if "setup" in take else "acquire_update_lock"
    script = f'''set -eu
die() {{ exit 1; }}; say() {{ :; }}
[[ "$OSTYPE" != msys && "$OSTYPE" != cygwin ]] || mkdir() {{ command mkdir -- "${{@: -1}}"; }}
source "$HELPERS/{take}"
sleep 60 >/dev/null 2>&1 & other=$!
trap 'kill "$other"' EXIT
mkdir "$LOCK_DIR"; echo "$other {started}" > "$LOCK_DIR/owner"
if (trap - EXIT; {call}) >/dev/null 2>&1; then echo taken; else echo refused; fi
[[ "$(cut -d " " -f 1 "$LOCK_DIR/owner")" == "$other" ]] && echo kept || echo mine
'''
    result = subprocess.run([BASH, "-c", script], capture_output=True, text=True, timeout=30, env={
        **os.environ, "ROOT": tmp_path.as_posix(), "HELPERS": (ROOT / "scripts").as_posix(), "OPS_DIR": (tmp_path / "ops").as_posix(),
        "LOCK_DIR": (tmp_path / ".spaceworks-update.lock").as_posix(), "SPACEWORKS_LEGACY_LOCK_ONLY": "1"})
    assert result.stdout.split() == [expected, "mine" if expected == "taken" else "kept"], result.stderr


@pytest.mark.skipif(not BASH, reason="requires Bash")
@pytest.mark.parametrize("take", ['source "$HELPERS/installer/setup-lock.sh"; acquire_setup_lock',
                                  'source "$HELPERS/update-lock.sh"; acquire_update_lock'])
def test_the_next_locked_run_removes_copies_of_the_settings_a_stopped_one_left(tmp_path, take):
    (tmp_path / ".env").write_text("SECRET_KEY=keep\n")
    for name in (".env.new.a1B2c3", ".env.new.0123456789abcdef", ".env.building.Z9y8X7", ".env.control-plane.q1W2e3"):
        (tmp_path / name).write_text("SECRET_KEY=copy\n")
    # Names that a person gives: a word, a word with a capital, a date.
    kept = [".env.building.before", ".env.control-plane.Backup", ".env.new.251225", ".env.new.backup", ".env.new.before-new-mail",
            ".env.pre-restore-1"]
    for name in kept:
        (tmp_path / name).write_text("SECRET_KEY=other\n")
    for path in tmp_path.glob(".env*"):
        path.chmod(0o600)
    if os.name != "nt":
        kept.append(".env.new.d4E5f6")  # everybody may read it: not one of ours
        (tmp_path / kept[-1]).write_text("SECRET_KEY=other\n")
        (tmp_path / kept[-1]).chmod(0o644)
    if os.name == "nt":  # Git Bash makes the folder but reports a failed mode.
        take = 'mkdir() { command mkdir -- "${@: -1}"; }; ' + take
    # The settings are locked by the folder in ROOT; the host-wide lock is not part of this.
    result = subprocess.run([BASH, "-c", f'set -eu; die() {{ echo "$*" >&2; exit 1; }}; say() {{ :; }}; {take}'],
                            capture_output=True, text=True, timeout=30, env={
        **os.environ, "ROOT": tmp_path.as_posix(), "HELPERS": (ROOT / "scripts").as_posix(), "OPS_DIR": (tmp_path / "ops").as_posix(),
        "LOCK_DIR": (tmp_path / ".spaceworks-update.lock").as_posix(), "SPACEWORKS_LEGACY_LOCK_ONLY": "1"})
    assert result.returncode == 0, result.stderr
    assert sorted(path.name for path in tmp_path.glob(".env*")) == sorted([".env", *kept])
    assert (tmp_path / ".env").read_text() == "SECRET_KEY=keep\n"


@pytest.mark.skipif(not BASH, reason="requires Bash")
@pytest.mark.parametrize("held", [False, True])
def test_the_next_update_removes_what_a_killed_one_left_but_not_a_download_in_use(tmp_path, held):
    """Only the holder of both locks removes them, and never the release of an unfinished rollback."""
    mine, rollback, killed = (tmp_path / f".spaceworks-update.{name}" for name in ("mine12", "roll34", "dead56"))
    for stage in (mine / "runtime/scripts", rollback / "scripts", killed / "runtime/scripts"):
        stage.mkdir(parents=True)
        (stage / "update.sh").write_text("")
    (tmp_path / ".spaceworks-rollback-active").write_text(rollback.name + "\n")
    leftovers = [tmp_path / name for name in (
        ".deploy-bundle.a1aaaa", ".deploy-recover.b2bbbb", "scripts/installer/.deploy-bundle.c3cccc",
        "backups/.rollback-state.d4dddd", "backups/.rollback-backup.e5eeee")]
    kept = [tmp_path / name for name in ("backups/pre-update-20261225T000000Z-1.dump", "scripts/installer/state.py",
        ".deploy-bundle.backup", ".deploy-notes.f6ffff", "backups/.rollback-state.before", ".spaceworks-update.backup/mine")]
    for path in (*leftovers, *kept):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
    # A second program holds the host lock in the refused case.
    take = f'flock() {{ return {int(held)}; }}; source "$HELPERS/update-lock.sh"; acquire_update_lock'
    result = subprocess.run([BASH, "-c", f'set -eu; die() {{ echo "$*" >&2; exit 1; }}; say() {{ :; }}; {take}'],
                            capture_output=True, text=True, timeout=30, env={
        **os.environ, "ROOT": tmp_path.as_posix(), "HELPERS": (ROOT / "scripts").as_posix(), "OPS_DIR": (tmp_path / "ops").as_posix(),
        "UPDATE_SCRIPT_DIR": (mine / "runtime/scripts").as_posix(),
        "LOCK_DIR": (tmp_path / ".spaceworks-update.lock").as_posix()})
    assert result.returncode == int(held), result.stderr
    assert all(path.exists() for path in (mine, rollback, *kept, tmp_path / ".spaceworks-update.lock"))
    assert [path for path in (killed, *leftovers) if path.exists()] == ([killed, *leftovers] if held else [])


def test_git_never_takes_a_copy_of_the_settings_along():
    """Reads the root .gitignore itself: the test image has no git binary."""
    names = [".env", ".env.new.a1B2c3", ".env.building.Z9y8X7", ".env.control-plane.q1W2e3"]
    rules = [line.strip() for line in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()]
    rules = [line for line in rules if line and not line.startswith("#")]

    def matches(name, rule):
        pattern = rule.lstrip("!").removeprefix("**/").removeprefix("/")
        return "/" not in pattern and fnmatchcase(name, pattern)

    # As in git, the last matching rule wins and "!" takes the name back.
    last = {name: [rule for rule in rules if matches(name, rule)][-1:] for name in names}
    ignored = [name for name in names if last[name] and not last[name][0].startswith("!")]
    assert ignored == names


def test_import_preflight_precedes_environment_and_has_management_role():
    source = (ROOT / "scripts/import-backup.sh").read_text()
    assert "--role management python manage.py preflight_backup_import" in source
    assert source.index("manage.py preflight_backup_import") < source.index("install_import_environment ||")
    helper = (ROOT / "scripts/installer/import-environment.sh").read_text()
    assert helper.index("refresh_compose_config ||") < helper.index("--force-recreate")
    assert "WORKER_SERVICES" in helper and "{{.Image}}" in helper


@pytest.mark.skipif(os.name == "nt", reason="requires POSIX fsync/ownership")
def test_import_journal_refuses_environment_only_rollback_after_restore_registration(tmp_path):
    ops = tmp_path / "ops"
    work = ops / "work/import-abc123"
    work.mkdir(parents=True)
    (work / "records.json").write_text("{}")
    backup = ".env.pre-restore-20261018T120000Z-123"
    (tmp_path / backup).write_text("SECRET_KEY=previous\n")
    command = [sys.executable, str(ROOT / "scripts/installer/import-journal.py")]

    def invoke(action, *extra):
        return subprocess.run([*command, action, str(tmp_path), str(ops), *extra],
                              capture_output=True, timeout=10)

    assert invoke("begin", str(work), backup, "sha256:" + "a" * 64).returncode == 0
    assert invoke("read").returncode == 0
    assert invoke("seal").returncode == 0
    result = invoke("read")
    assert result.returncode == 1 and b"Environment-only rollback is refused" in result.stderr
    restore_id = "11111111-2222-3333-4444-555555555555"
    assert invoke("registered", restore_id).returncode == 0
    assert restore_id.encode() in invoke("read").stderr
    assert (tmp_path / backup).read_text() == "SECRET_KEY=previous\n"


@pytest.mark.skipif(not BASH, reason="requires Bash")
def test_ambiguous_import_stops_writers_and_retains_environment(tmp_path):
    (tmp_path / ".env").write_text("SECRET_KEY=imported\n")
    result = subprocess.run([BASH, "-c", '''set -euo pipefail
source "$HELPER"
compose() { printf '%s\n' "$*" >> "$CALLS"; }
COMPOSE=(compose); APP_SERVICE=backend; WORKER_SERVICES=(live worker beat)
import_env_applied=1; import_env_ambiguous=1
rollback_import_environment
'''], env={**os.environ, "HELPER": (ROOT / "scripts/installer/import-environment.sh").as_posix(),
            "CALLS": (tmp_path / "calls").as_posix()}, capture_output=True, text=True, timeout=10)
    assert result.returncode == 1
    assert (tmp_path / "calls").read_text().strip() == "stop backend live worker beat"
    assert (tmp_path / ".env").read_text() == "SECRET_KEY=imported\n"


# test_full_installer_has_no_free_profile_mode was rewritten into
# tests/cloud/installer/test_free_profile_option.py (owner: offer free as an opt-in).


@pytest.mark.skipif(not BASH, reason="requires Bash")
def test_failed_compose_render_cannot_be_hidden_by_later_successful_help(tmp_path):
    result = subprocess.run([BASH, "-c", '''set -euo pipefail
docker() { [[ "$*" != *config* ]] || return 2; echo '--wait --no-deps --force-recreate --remove-orphans'; }
source "$HELPER"
probe_compose_capabilities || exit $?
echo should-not-complete
'''], env={**os.environ, "ROOT": ROOT.as_posix(),
            "HELPER": (ROOT / "scripts/installer/compose-capabilities.sh").as_posix()},
        capture_output=True, text=True, timeout=10)
    assert result.returncode == 2 and "should-not-complete" not in result.stdout


@pytest.mark.skipif(not BASH, reason="requires Bash")
def test_missing_station_pepper_is_backfilled_once_under_operation_lock(tmp_path):
    (tmp_path / ".env").write_text("SECRET_KEY=existing\n")
    command = '''set -euo pipefail
die() { echo "$*" >&2; exit 1; }
source "$REPO/scripts/setup-question-input.sh"
source "$REPO/scripts/compose-deployment.sh"
source "$REPO/scripts/installer/setup-state.sh"
SPACEWORKS_OPERATION_LOCK_HELD=1
ensure_station_pepper no-refresh
'''
    env = {**os.environ, "ROOT": tmp_path.as_posix(), "REPO": ROOT.as_posix()}
    first = subprocess.run([BASH, "-c", command], env=env, capture_output=True, text=True, timeout=10)
    assert first.returncode == 0, first.stderr
    original = (tmp_path / ".env").read_bytes()
    assert b"EVENT_STATION_PIN_PEPPER=" in original
    second = subprocess.run([BASH, "-c", command], env=env, capture_output=True, text=True, timeout=10)
    assert second.returncode == 0 and (tmp_path / ".env").read_bytes() == original


@pytest.mark.skipif(not BASH, reason="requires Bash")
def test_unsupported_legacy_layout_refuses_before_provider_backup_or_environment_changes(tmp_path):
    (tmp_path / ".spaceworks-version").write_text(VERSION)
    (tmp_path / ".spaceworks-layer").write_text("tls")
    (tmp_path / ".env").write_text("SECRET_KEY=old\n")
    result = subprocess.run([BASH, "-c", '''set -euo pipefail
die() { echo "$*" >&2; exit 1; }
docker() { echo unexpected-docker; exit 99; }
python3() { echo unexpected-provider; exit 99; }
source "$HELPER"
transition_pre_h1
'''], env={**os.environ, "ROOT": tmp_path.as_posix(), "OPS_DIR": (tmp_path / "ops").as_posix(),
            "UPDATE_SCRIPT_DIR": (ROOT / "scripts").as_posix(), "HELPER": (ROOT / "scripts/installer/pre-h1.sh").as_posix()},
        capture_output=True, text=True, timeout=10)
    assert result.returncode == 1 and "Unsupported" in result.stderr
    assert "unexpected-" not in result.stdout
    assert (tmp_path / ".env").read_text() == "SECRET_KEY=old\n"


@pytest.fixture
def legacy_transition(tmp_path):
    old = "0.9.2-main.1.aaaaaaaaaaaa"
    staged = tmp_path / "staged/scripts"
    (staged / "installer").mkdir(parents=True)
    (tmp_path / "scripts").mkdir()
    (tmp_path / "ops").mkdir()
    (tmp_path / ".spaceworks-version").write_text(old)
    (tmp_path / "docker-compose.prod.yml").write_text("verified legacy compose\n", newline="\n")
    (tmp_path / ".env").write_text(
        "POSTGRES_APP_PASSWORD=fixture\nSPACEWORKS_SCHEDULER_MODE=image\nEVENT_STATION_PIN_PEPPER=fixture\n"
        f"SPACEWORKS_REPOSITORY={REPOSITORY}\nSPACEWORKS_OPS_HOST_DIR=/ops\nSPACEWORKS_HOST_STATE_DIR=/state\n",
        newline="\n",
    )
    for name in ("setup-question-input.sh", "setup-write-environment.sh", "retire-update-tombstone.sh",
                 "installer/environment-continuity.sh", "installer/legacy-identity.py", "installer/capacity.sh"):
        (staged / name).touch()
    (staged / "setup-host-orchestration.sh").write_text(r'''
prepare_compose_wrapper() {
  printf 'prepare|%s|%s\n' "$HOST_CONFIG_IMAGE" "$*" >> "$ROOT/trace"
  touch "$OPS_DIR/database-pointer.env"
}
install_producer_capability() { :; }
''', newline="\n")
    (staged / "installer/restore-key.sh").write_text(
        'ensure_restore_key() { echo made >> "$ROOT/restore-key-calls"; }\n', newline="\n")
    wrapper = staged / "spaceworks-compose.sh"
    wrapper.write_text(r'''#!/usr/bin/env bash
printf 'compose|%s|%s|%s|%s\n' "$MAKERSPACE_IMAGE_TAG" "$*" \
  "${SPACEWORKS_INITIALIZE_DATABASE_NAME:-}" "${SPACEWORKS_INITIALIZE_DATABASE_OID:-}" >> "$ROOT/trace"
[[ "$*" != *"up -d"* || "$FAIL_STAGE" != start ]]
''', newline="\n")
    wrapper.chmod(0o755)
    return {
        "ROOT": tmp_path.as_posix(), "UPDATE_SCRIPT_DIR": staged.as_posix(),
        "OPS_DIR": (tmp_path / "ops").as_posix(), "OLD": old, "TARGET": VERSION,
        "SPACEWORKS_REPOSITORY": REPOSITORY, "REPO": ROOT.as_posix(), "TEST_PYTHON": Path(sys.executable).as_posix(),
    }


def start_transition(tmp_path, environment, *, failure, retry=False):
    command = r'''set -euo pipefail
die() { echo "$*" >&2; exit 1; }
COMPOSE=(unused)
REQUESTED_VERSION=''
SPACEWORKS_OPERATION_LOCK_HELD=1
MAKERSPACE_BACKEND_IMAGE=fixture/backend
MAKERSPACE_FRONTEND_IMAGE=fixture/frontend
export MAKERSPACE_IMAGE_TAG=ambient-old-tag
source "$REPO/scripts/compose-deployment.sh"
deployment_services
source "$REPO/scripts/update-release-bundle.sh"
docker() {
  case "$1" in
    compose)
      printf 'compose|%s|%s\n' "$MAKERSPACE_IMAGE_TAG" "$*" >> "$ROOT/trace"
      case "$*" in
        *'ps -q backend') echo legacy-backend ;;
        *'config --format json') printf '{"services":{"backend":{"image":"fixture/backend:%s"}}}\n' "$TARGET" ;;
        *'pg_dump'*) echo private-backup ;;
        *'exec -T backend'*) echo 'makerspace_manager|12345' ;;
        *'stop backend live worker beat') ;;
        *) return 98 ;;
      esac ;;
    inspect) echo "fixture/backend:$OLD" ;;
    pull)
      printf 'pull|%s\n' "$2" >> "$ROOT/trace"
      [[ "$FAIL_STAGE" != pull ]] ;;
    *) return 97 ;;
  esac
}
python3() {
  if [[ "$*" == *'/installer/release-fetch.py'* ]]; then
    local selected='' directory=''
    while (($#)); do
      case "$1" in
        --version) selected="$2"; shift ;;
        --destination) directory="$2"; shift ;;
      esac
      shift
    done
    selected="${selected:-$TARGET}"
    printf 'verified|%s\n' "$selected" >> "$ROOT/trace"
    mkdir -p "$directory/runtime"
    cp "$ROOT/docker-compose.prod.yml" "$directory/runtime/docker-compose.prod.yml"
    printf '%s\n' "$selected"
  else
    "$TEST_PYTHON" "$@"
  fi
}
validate_host_bundle() { test -f "$1/docker-compose.prod.yml"; }
provision_update_recovery() {
  validate_host_bundle "$1/runtime" && printf 'recovery|%s\n' "$version" >> "$ROOT/trace"
}
check_container_names() { :; }
plan_key_backfill() { :; }
apply_key_backfill() { :; }
backfill_absent_continuity_keys() { :; }
backfill_platform_staff_origin() { :; }
forward_installer_environment() { :; }
retire_update_tombstone() { :; }
require_upgrade_capacity() { :; }
require_operation_capacity() { :; }
install_staged_host_bundle() {
  validate_host_bundle "$1"
  cp "$UPDATE_SCRIPT_DIR/"{spaceworks-compose,setup-host-orchestration}.sh "$ROOT/scripts/"
}
create_rollback_snapshot() { echo private-backup > "$ROOT/backups/$backup_name"; }
prepare_host_bundle_snapshot() { :; }
save_release_rollback() { :; }
check_update_backup_before_migration() { printf 'compare-backup\n' >> "$ROOT/trace"; }
checkpoint_migrated_release() { printf 'checkpoint\n' >> "$ROOT/trace"; }
prepare_update_runtime() { "${COMPOSE[@]}" prepare; }
start_update_runtime() { "${COMPOSE[@]}" up -d --no-deps --remove-orphans; }
refresh_update_proxy_edges() { :; }
verify_running_release() { "${COMPOSE[@]}" exec -T backend readiness; }
source "$REPO/scripts/installer/pre-h1.sh"
transition_pre_h1
'''
    env = without_keys(**environment, FAIL_STAGE=failure)
    if retry:
        env["UPDATE_SCRIPT_DIR"] = (tmp_path / "scripts").as_posix()
    return subprocess.run([BASH, "-c", command], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)


@pytest.mark.skipif(not BASH, reason="requires Bash")
def test_pre_h1_pins_every_compose_command_and_retries_failed_start(tmp_path, legacy_transition):
    first = start_transition(tmp_path, legacy_transition, failure="start")
    assert (tmp_path / "restore-key-calls").read_text().split() == ["made"], first.stderr
    assert first.returncode == 1, first.stderr
    assert "Pre-H1 startup failed. Retry with:" in first.stderr and f"--version {VERSION}" in first.stderr
    record = json.loads((tmp_path / ".spaceworks-transition.json").read_text())
    assert record["phase"] == "prepared" and record["target"] == VERSION
    assert record["identity"] == "makerspace_manager|12345"
    assert (tmp_path / ".spaceworks-version").read_text() == legacy_transition["OLD"]

    retry = start_transition(tmp_path, legacy_transition, failure="", retry=True)
    assert retry.returncode == 0, retry.stderr
    trace = (tmp_path / "trace").read_text().splitlines()
    compose = [line for line in trace if line.startswith("compose|")]
    assert {line.split("|")[1] for line in compose} == {VERSION}
    stop, = [line for line in compose if line.endswith("stop backend live worker beat")]
    assert trace.index(f"verified|{VERSION}") < trace.index(f"recovery|{VERSION}") < trace.index(stop)
    assert trace.index(f"verified|{VERSION}") < trace.index(f"pull|fixture/backend:{VERSION}") < trace.index(stop)
    assert trace.index(f"pull|fixture/frontend:{VERSION}") < trace.index(stop)
    assert f"prepare|fixture/backend:{VERSION}|--image-pulled" in trace
    assert compose.count(f"compose|{VERSION}|bundled prepare|makerspace_manager|12345") == 2
    assert compose.count(f"compose|{VERSION}|bundled up -d --no-deps --remove-orphans||") == 2
    assert compose[-4] == f"compose|{VERSION}|bundled stop backend worker beat live||"
    assert trace.index("compare-backup") < trace.index(f"compose|{VERSION}|bundled prepare|makerspace_manager|12345")
    assert trace.count("checkpoint") == 1
    assert compose[-1] == f"compose|{VERSION}|bundled exec -T backend readiness||"
    assert len(list((tmp_path / "backups").glob("*.dump"))) == 1


@pytest.mark.skipif(not BASH, reason="requires Bash")
def test_pre_h1_pull_failure_never_stops_writers_or_creates_transition_journal(tmp_path, legacy_transition):
    result = start_transition(tmp_path, legacy_transition, failure="pull")
    assert result.returncode == 1
    assert "Cannot pull the pre-H1 target backend image." in result.stderr
    assert "stop backend" not in (tmp_path / "trace").read_text()
    assert not (tmp_path / ".spaceworks-transition.json").exists()

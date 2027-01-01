"""A throwaway server for update tests: the real scripts and the real digest check, with Docker replaced.

``fake_docker.py`` below stands in for the few container programs whose result matters (the digest check,
the digest records, their snapshot and the rollback record). It runs the real modules on the host paths
behind the container mounts, without their root-only file ownership.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASH = shutil.which("bash")
OLD = "0.5.0-main.1.aaaaaaaaaaaa"
NEW = "0.6.0-main.2.bbbbbbbbbbbb"
POINTER = "DATABASE_URL='postgres://fixture'\nSPACEWORKS_DB_POINTER_GENERATION=1\n"

FAKE_DOCKER = r'''
import importlib.util, json, os, re, sys
from pathlib import Path

repo, *arguments = sys.argv[1:]
mounts, program = {}, []
index = 0
while index < len(arguments):
    if arguments[index] == "-v":
        host, container = re.fullmatch(r"((?:[A-Za-z]:|/).*?):(/[^:]*)(?::ro)?", arguments[index + 1]).groups()
        if os.name == "nt":  # Git Bash names: /c/... and /tmp/...
            host = re.sub(r"^/tmp/", lambda _: os.environ["TEST_TEMP"] + "/", host)
            host = re.sub(r"^/([a-z])/", r"\1:/", host)
        mounts[container] = host
        index += 1
    index += 1

def host(path):
    for container in sorted(mounts, key=len, reverse=True):
        if path == container or path.startswith(container.rstrip("/") + "/"):
            return mounts[container] + path[len(container):]
    return path

def load(path):
    spec = importlib.util.spec_from_file_location("container_program", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

sys.path.insert(0, repo + "/backend")
os.environ["SPACEWORKS_UPDATE_INSTALL_DIR"] = host("/repo")
script = next((i for i, value in enumerate(arguments) if value.endswith(".py")), None)
name = Path(arguments[script]).name if script is not None else ""
if name in ("validate-compose-wrapper.py", "configure-compose-wrapper.py"):
    options = [host(value) for value in arguments[script + 1:]]
    module = load(host(arguments[script]))
    if name.startswith("validate"):
        real = module.validate_compose_wrapper
        module.validate_compose_wrapper = lambda **facts: real(**facts, require_root_owned=False)
        sys.exit(module.main(options))
    parsed = module.arguments(options)
    facts = module.configuration_facts(topology=parsed.topology, static_env=parsed.static_env,
                                       compose_files=parsed.compose_file)
    Path(parsed.record).write_text(json.dumps(facts), encoding="utf-8")
elif "records.json" in arguments[-1]:  # record-snapshot.py, given as a program text
    ops, target, action = Path(host("/ops")), Path(host(arguments[-1])), arguments[-3]
    current = {path.name: path.read_text(encoding="utf-8") for path in ops.glob("compose-topology*.json")}
    if action == "snapshot":
        target.write_text(json.dumps(current), encoding="utf-8")
    else:
        saved = json.loads(target.read_text(encoding="utf-8"))
        for record in current:
            (ops / record).unlink()
        for record, text in saved.items():
            (ops / record).write_text(text, encoding="utf-8")
elif name == "update-rollback-record.py":
    module = load(host(arguments[script]))
    if os.name == "nt":
        for missing in ("O_NOFOLLOW", "O_NONBLOCK"):
            setattr(os, missing, 0)
        module.check_record_file = module.log = lambda *_: None
        module.write_record = lambda path, record: path.write_text(json.dumps(record), encoding="utf-8")
    module.receipts.check_private = lambda path, *_, **__: path.stat()
    try:
        module.main(arguments[script + 1], host(arguments[script + 2]), *arguments[script + 3:])
    except (OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(f"rollback_backup_unverified: {error}")
'''

DOCKER = r'''
if [[ "$1" == compose ]]; then
  shift
  while [[ "$1" == --env-file || "$1" == -f || "$1" == --project-directory ]]; do shift 2; done
  [[ "$1" != version ]] || exit 0
  exec fake-compose bundled "$@"
fi
printf '%s\n' "$*" >> "$TEST_DOCKER_LOG"
case "$*" in
  "run "*/validate-compose-wrapper.py*|"run "*/configure-compose-wrapper.py*|"run "*records.json*|"run "*/update-rollback-record.py*)
    MSYS_NO_PATHCONV=1 exec "$TEST_PYTHON" "$TEST_FAKE_DOCKER" "$TEST_REPO" "$@" ;;
  "inspect --format {{.State.StartedAt}} "*) echo "${TEST_APP_STARTED:-2020-01-01T00:00:00Z}"; exit 0 ;;
  "run "*" -s") cat >/dev/null; printf 'age1%058d\n' 0; exit 0 ;;
  "pull "*) [[ "${TEST_PULL_FAILS:-0}" != 1 ]] || exit 1 ;;
  "image inspect --format {{index .Config.Labels "*) printf '%s%028d\n' "${TEST_RELEASE##*.}" 0; exit 0 ;;
  "image inspect "*) [[ " ${TEST_MISSING_IMAGES:-} " != *" ${!#} "* ]] || exit 1; printf 'sha256:%064d\n' 0; exit 0 ;;
esac
exec base-docker "$@"
'''

# The updater ends here as if the power had gone: nothing after this line runs, not even its own cleanup.
STOP = r'''
stop_here() { [[ "${TEST_STOP:-}" != "$1" ]] || { trap - EXIT; exit 137; }; }
stop_around() {
  eval "real_$(declare -f "$1")"
  eval "$1() { stop_here before-$1; [[ \"\${TEST_STOP:-}\" != fail-$1 ]] || return 1; real_$1 \"\$@\" || return; stop_here after-$1; }"
}
'''
STOPS = {
    "scripts/installer/update-resume.sh": "stop_around record_update_checkpoint",
    "scripts/install-host-bundle.sh": "stop_around install_staged_host_bundle",
    "scripts/setup-host-orchestration.sh": "[[ -v TEST_WRAPPED ]] || { TEST_WRAPPED=1; stop_around refresh_compose_config; }",
    "scripts/installer/update-rollback-state.sh": "stop_around check_update_backup_before_migration",
    "scripts/installer/update-backup.sh": "stop_around seal_update_backups\nstop_around prepare_update_runtime\nstop_around start_update_runtime",
}

# Writers run until they are stopped and again after they are started.
WRITERS = r'''
state="$TEST_RECOVERY_DIR/writers-stopped"
case "$*" in
  "bundled stop "*) : > "$state" ;;
  "bundled up -d --no-deps "*)
    [[ "${TEST_OLD_START_FAILS:-0}" != 1 || "${MAKERSPACE_IMAGE_TAG:-}" == "$TEST_RELEASE" ]] || exit 1
    rm -f -- "$state" ;;
  "bundled up -d") rm -f -- "$state" ;;
  "bundled ps -q --status running "*) [[ -e "$state" ]] || echo service-container; exit 0 ;;
  # As with the real program: a stopped app cannot run a command and is not in the list of running containers.
  "bundled exec -T backend "*) [[ ! -e "$state" ]] || exit 1 ;;
  "bundled ps -q backend"|"bundled ps --quiet backend") [[ ! -e "$state" ]] || exit 0 ;;
esac
'''


def posix(value):
    """A path as Git Bash writes it; unchanged on Linux."""
    value = Path(value).as_posix()
    return re.sub(r"^([A-Za-z]):/", lambda match: f"/{match[1].lower()}/", value)


def script(path, source):
    path.write_text("#!/usr/bin/env bash\n" + source, encoding="utf-8", newline="\n")
    path.chmod(0o755)


def windows_stand_ins(bins):
    """What apply-settings.sh needs and Git Bash cannot give: flock, and `mkdir -m` in a Windows temp folder."""
    if os.name != "nt":
        return
    mkdir = Path(shutil.which("mkdir", path=str(Path(BASH).parent)) or "/usr/bin/mkdir").as_posix()
    mkdir = re.sub(r"^([A-Za-z]):/", lambda match: f"/{match[1].lower()}/", mkdir)
    script(bins / "mkdir", f"""args=()
while (($#)); do
  if [[ "$1" == -m ]]; then shift 2; else args+=("$1"); shift; fi
done
exec "{mkdir}" "${{args[@]}}"
""")
    if not shutil.which("flock"):
        script(bins / "flock", "exit 0\n")


class Server:
    def __init__(self, host, settings=""):
        self.root, environment = host
        self.settings = self.root / ".env"
        self.stage = self.root / "download" / "runtime"
        bins = self.root / "bin"
        shutil.copy(self.root / "scripts/spaceworks-compose.sh", bins / "fake-compose")
        fake = (bins / "fake-compose").read_text(encoding="utf-8").partition("\n")[2]
        script(bins / "fake-compose", WRITERS + fake)
        (bins / "docker").replace(bins / "base-docker")
        script(bins / "docker", DOCKER)
        (self.root / "fake_docker.py").write_text(FAKE_DOCKER, encoding="utf-8")
        shutil.copy(ROOT / "scripts/spaceworks-compose.sh", self.root / "scripts/spaceworks-compose.sh")
        # The downloaded release: the same scripts, one of them marked, and another X.Y.Z.
        manifest = (ROOT / "scripts/install-host-bundle.sh").read_text(encoding="utf-8")
        for name in re.search(r"HOST_BUNDLE_FILES=\((.*?)\n  \)", manifest, re.S)[1].split():
            target = self.stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(self.root / name, target)
        for name, stops in STOPS.items():
            with (self.stage / name).open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(STOP + stops + "\n")
        # The verified download keeps the archive beside the unpacked files; a Linux run reads it.
        (self.stage.parent / "release.tar.gz").write_bytes(b"fixture archive")
        (self.root / "VERSION").write_text("0.5.0\n", encoding="utf-8", newline="\n")
        (self.stage / "VERSION").write_text("0.6.0\n", encoding="utf-8", newline="\n")
        (self.stage / ".spaceworks-release.json").write_text(
            f'{{"schema_version":1,"repository":"SpaceWorks-Labs/SpaceWorks","release":"{NEW}",'
            f'"commit":"{NEW[-12:]}{"0" * 28}","archive_sha256":"{"c" * 64}"}}', encoding="utf-8")
        # Keep the managed-file record out: it proves file ownership, which is not what these tests are about.
        (self.root / ".git").mkdir()
        with self.settings.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write("SPACEWORKS_SCHEDULER_MODE=image\n" + settings)
        (self.root / "ops/database-pointer.env").write_text(POINTER, encoding="utf-8", newline="\n")
        self.environment = {
            name: posix(value) if name.startswith(("TEST_", "SPACEWORKS_", "TMPDIR")) and ":" in value[:3] else value
            for name, value in environment.items()
        }
        self.environment |= {
            "TEST_PYTHON": Path(sys.executable).as_posix(), "TEST_FAKE_DOCKER": (self.root / "fake_docker.py").as_posix(),
            "TEST_TEMP": Path(tempfile.gettempdir()).as_posix(), "TEST_REPO": ROOT.as_posix(), "TEST_DOCKER_LOG": posix(self.root / "docker.log"), "TEST_RELEASE": NEW,
            "SPACEWORKS_UPDATE_INSTALL_DIR": posix(self.root),
            "PATH": str(self.root / "bin") + os.pathsep + environment["PATH"],
        }
        self.record_settings()

    def bash(self, *command, **changes):
        return subprocess.run([BASH, *command], cwd=self.root, env={**self.environment, **changes},
                              capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              timeout=1800 if os.name == "nt" else 180)  # a whole update takes minutes in Git Bash

    def record_settings(self):
        """Make the digest records for the files as they are now, as a finished setup does."""
        result = self.bash("-c", 'ROOT="$SPACEWORKS_UPDATE_INSTALL_DIR"; OPS_HOST_DIR="$SPACEWORKS_OPS_HOST_DIR"; '
                           "HOST_CONFIG_IMAGE=fixture; source scripts/setup-host-orchestration.sh; "
                           "migrate_renamed_release_owner() { :; }; refresh_compose_config")
        assert result.returncode == 0, result.stderr

    def wrapper(self, *arguments):
        return self.bash("scripts/spaceworks-compose.sh", "bundled", *(arguments or ("version",)))

    def update(self, *options, **changes):
        """Run the updater of the downloaded release, as the one-line installer does."""
        return self.bash(posix(self.stage / "scripts/update.sh"), "--no-module-changes", *options,
                         **{"SPACEWORKS_SELECTED_BUNDLE_VERSION": NEW, **changes})

    def switch_mail(self, during_the_test, **changes):
        """The real service switch to another mail server, without its questions. The outside test is replaced."""
        text = (self.root / "scripts/switch-services.sh").read_text(encoding="utf-8")
        script(self.root / "scripts/switch-test.sh", text.rsplit('case "$COMPONENT" in', 1)[0] + f"""
run_outside_checks() {{ {during_the_test}; }}
rewrite_env EMAIL_HOST
env_setting EMAIL_HOST untested.example.org
apply_services
""")
        return self.bash("scripts/switch-test.sh", **changes)

    def compose_log(self):
        path = self.root / "compose.log"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def version(self):
        return (self.root / ".spaceworks-version").read_text(encoding="utf-8").strip()

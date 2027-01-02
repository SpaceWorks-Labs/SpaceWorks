"""Installer regressions using temporary deployments and stubbed host commands."""
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
BASH = shutil.which("bash")
if os.name == "nt" and (Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/bin/bash.exe").is_file():
    BASH = str(Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/bin/bash.exe")

WORK_PATH_STUB = r"""
resolve_host_paths() { OPS_DIR="$ROOT/ops"; }
work_path() {
  printf '%s\n' "$*" >> "$TEST_TMP/work-path-args"
  local action="$1" rel; shift
  case "$action" in
    remove) for rel; do rm -f -- "$OPS_DIR/work/$rel"; done ;;
    remove-tree) rm -rf -- "$OPS_DIR/work/$1" ;;
    read) cat -- "$OPS_DIR/work/$1" ;;
    copy) cat -- "$OPS_DIR/work/$1" > "$2" ;;
    *) return 90 ;;
  esac
}
"""
# line-install-02-r5 F2: root creates only the workspace itself (one name below work/) and its own
# private directory beside work/.
MKDIR_STUB = r"""
if [[ "$1" == -p && "$2" == -- && "$3" == */ops/restore-* ]]; then exec /usr/bin/mkdir "$@"; fi
printf '%s\n' "$*" >> "$TEST_TMP/mkdir-args"
[[ "$1" == -p && "$2" == -- && "$3" == */ops/work/restore-* && "$3" != */bundle && -d "$3" ]]
"""


IMPORT_PRIVATE_STUB = r"""
root_file() { case "$1" in read) cat -- "$ROOT/$2" ;; *) return 90 ;; esac; }
prepare_import_private() { IMPORT_PRIVATE="$(mktemp -d "$OPS_DIR/import-private.XXXXXX")"; }
remove_import_private() { [[ -z "${IMPORT_PRIVATE:-}" ]] || rm -rf -- "$IMPORT_PRIVATE"; }
"""


@unittest.skipUnless(BASH and (ROOT / "scripts/dev.sh").is_file(), "requires Bash and repository scripts")
class InstallerShellTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "bin").mkdir()
        (self.root / "tmp").mkdir()
        self.env = {
            "PATH": os.environ["PATH"],
            "TEST_BIN": (self.root / "bin").as_posix(),
            "TEST_TMP": (self.root / "tmp").as_posix(),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        }
        self.stub("bin/docker", 'echo "unexpected container command: $*" >&2; exit 90')

    def copy(self, *names):
        # Every script that reads the settings file loads this one shared helper.
        for name in ("scripts/installer/env-file.sh", *names):
            dst = self.root / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, dst)

    def stub(self, name, body):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"#!/usr/bin/env bash\n{body}\n", encoding="utf-8", newline="\n")
        path.chmod(0o700)

    @staticmethod
    def bash_path(path):
        # Git Bash mounts drives at /c/...; the restore scripts require absolute POSIX key paths.
        text = Path(path).as_posix()
        return f"/{text[0].lower()}{text[2:]}" if os.name == "nt" and text[1:2] == ":" else text

    def bash(self, *args, cwd=None):
        prefix = """
            if command -v cygpath >/dev/null; then
                TEST_BIN="$(cygpath -u "$TEST_BIN")"; TEST_TMP="$(cygpath -u "$TEST_TMP")"
            fi
            export PATH="$TEST_BIN:$PATH" TMPDIR="$TEST_TMP"
        """
        command = ("-c", prefix + args[1], *args[2:]) if args[0] == "-c" else (
            "-c", prefix + '\nsource "$0" "$@"', *args,
        )
        return subprocess.run(
            [BASH, "--noprofile", "--norc", *command], cwd=cwd or self.root, env=self.env,
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20,
            start_new_session=(os.name == "posix"),
        )

    def test_affected_selector_failure_does_not_pass(self):
        self.copy("scripts/dev.sh")
        self.stub("bin/python", "exit 2")
        for scope in ("backend", "frontend"):
            with self.subTest(scope=scope):
                result = self.bash("scripts/dev.sh", "affected", scope)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(f"Could not select affected {scope} tests.", result.stderr)
                self.assertNotIn("No affected", result.stderr + result.stdout)
                self.assertNotIn("unexpected container command", result.stderr)
        self.stub("bin/python", "echo")
        result = self.bash("scripts/dev.sh", "affected", "backend")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr.strip(), "No affected backend tests.")

    def test_database_and_redis_require_tls_for_public_dns(self):
        self.copy("scripts/installer/outside-services.sh", "scripts/installer/outside-signin.sh")
        for entry, url, message in (
            ("db_url_problem", "postgres://u:p@10.example.test:5432/db", "A database on another network must use TLS"),
            ("redis_url_problem", "redis://u:p@127.0.0.1.example.test:6379", "An outside Redis must be reached over TLS"),
        ):
            with self.subTest(entry=entry):
                result = self.bash("-c", f'source scripts/installer/outside-services.sh; {entry} "$1"', "_", url)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(message, result.stdout)
        result = self.bash("-c", """
            set -eu
            source scripts/installer/outside-services.sh
            db_url_problem postgres://u:p@172.16.0.1:5432/db
            redis_url_problem redis://u:p@192.168.255.254:6379
            redis_url_problem redis://[::1]:6379
            if outside_host_is_private 10.0.0.256 || outside_host_is_private 10.0.0.01; then exit 90; fi
            """)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_noninteractive_email_requires_tls_with_credentials(self):
        self.copy("scripts/setup-question-input.sh", "scripts/installer/outside-services.sh",
                  "scripts/installer/outside-signin.sh")
        result = self.bash("-c", """
            set -euo pipefail
            source scripts/setup-question-input.sh
            source scripts/installer/outside-services.sh
            SETUP_NON_INTERACTIVE=1 HTTPS_MODE=1
            declare -A INPUT_USED=() INPUT_ANSWERS=(
              [EMAIL_CHOICE]=2 [SMTP_HOST]=smtp.example.test [SMTP_PASSWORD]=fixture-password [SMTP_TLS]=N
            )
            ask_outside_services || exit $?
            """)
        self.assertEqual(result.returncode, 64, result.stderr)
        self.assertIn("A mail server on another network must use STARTTLS", result.stderr)
        self.assertNotIn("fixture-password", result.stdout + result.stderr)

    def test_unverified_compose_plugin_stage_is_removed(self):
        self.copy("scripts/installer/install-runtime.sh")
        self.stub("scripts/installer/host-paths.sh", "validate_host_path() { return 0; }")
        self.stub("scripts/installer/host-preflight.sh", "HOST_KIND=linux; missing=(); PACKAGE_FAMILY=apt; MISSING_DOCKER=0; MISSING_COMPOSE=0")
        self.copy("scripts/installer/linux-dependencies.sh")
        self.stub("scripts/setup-questions.sh", """
            ask_setup_questions() { HTTPS_MODE=3 STORAGE=2 HOSTING_MODEL=1; }
            persist_setup_answers() { return 0; }
            """)
        self.stub("bin/docker", "exit 1")
        self.stub("bin/df", "printf 'header\\na b c 100000000\\n'")
        self.stub("bin/awk", """
            if [[ "$*" == *wanted* ]]; then exit 0; fi
            exec /usr/bin/awk "$@"
            """)
        self.stub("bin/python3", """
            [[ "$1" == */compose-plugin.py ]] || exit 91
            printf 'unverified\\n' > "$3/compose-plugin"
            echo 'stub download failed' >&2
            exit 1
            """)
        result = self.bash("-c", """
            REPO_ARG= VERSION=1.0.0 ARCH=amd64 STAGE_DIR="$PWD" ARCHIVE=
            SPACEWORKS_DIR="$PWD/new-install" SPACEWORKS_INSTALL_DRY_RUN=0
            source scripts/installer/install-runtime.sh
            """)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("stub download failed", result.stderr)
        self.assertIn("Could not verify Compose.", result.stderr)
        self.assertEqual(list((self.root / "tmp").iterdir()), [])

    def recovery_stubs(self):
        self.stub("scripts/installer/restore-owner.sh", """
            require_restore_root() { return 0; }
            require_trusted_restore_helpers() { return 0; }
            """)
        # The real identity_file_canonical; work_path is replaced by a logging Bash walk (the
        # Python helper needs O_NOFOLLOW, which the Windows harness lacks; it has unit tests).
        real = (ROOT / "scripts/installer/host-paths.sh").read_text(encoding="utf-8")
        self.stub("scripts/installer/host-paths.sh", real + WORK_PATH_STUB)
        self.stub("scripts/compose-deployment.sh", "deployment_services() { APP_SERVICE=backend; WORKER_SERVICES=(worker); }; check_only_stored_keys() { :; }; check_file_only_names() { :; }; SAVED_KEY_NAMES=(SECRET_KEY); FILE_ONLY_NAMES=(PII_KEY_BROKER)")
        self.stub("bin/uname", "echo Linux")
        self.stub("bin/id", "echo 1000")
        self.stub("bin/stat", """case "$2" in %u) echo 0;; %a) echo 755;; %h) echo 1;; *) exit 90;; esac""")
        self.stub("bin/flock", "exit 0")

    def test_import_resolves_caller_archive_and_identity(self):
        self.copy("scripts/import-backup.sh")
        self.recovery_stubs()
        self.stub("scripts/installer/import-environment.sh", ":")
        self.stub("scripts/installer/capacity.sh", "require_operation_capacity() { return 1; }")
        (self.root / "ops").mkdir()
        downloads = self.root / "downloads"
        downloads.mkdir()
        (downloads / "backup.tar.age").touch()
        (downloads / "identity.txt").touch()
        self.env["BACKUP_AGE_IDENTITY_FILE"] = "identity.txt"
        entry = "../scripts/import-backup.sh"
        result = self.bash(entry, "./backup.tar.age", "admin", cwd=downloads)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Insufficient measured import capacity; no archive copied.", result.stderr)
        result = self.bash(entry, "./missing.tar.age", "admin", cwd=downloads)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Archive not found:", result.stderr)
        self.assertIn("missing.tar.age", result.stderr)

    def test_compose_documented_commands_keep_their_local_flags(self):
        self.copy("scripts/spaceworks-compose.sh", "scripts/spaceworks-repository.sh", "scripts/compose-deployment.sh")
        self.stub("scripts/installer/host-paths.sh", 'resolve_host_paths() { OPS_DIR="$ROOT/ops"; }')
        self.stub("bin/docker", """
            case "$1" in
              run) exit 0 ;;
              compose) printf '%s\\n' "$@" ;;
              *) exit 90 ;;
            esac
            """)
        (self.root / ".env").touch()
        entry = "scripts/spaceworks-compose.sh"
        commands = []
        for document in ("scripts/installer/install-finish.sh", "docs/update-recovery.md"):
            source = (ROOT / document).read_text(encoding="utf-8")
            commands.extend(re.findall(r'(?m)\bbash scripts/spaceworks-compose\.sh bundled ([a-z][a-z0-9 -]+)(?=["\n])', source))
        self.assertIn("logs -f backend", commands)
        self.assertIn("rm -f app", commands)
        for command in commands:
            with self.subTest(command=command):
                args = shlex.split(command)
                expected = [({"logs": "--follow", "rm": "--force"}[args[0]] if arg == "-f" else arg) for arg in args]
                result = self.bash(entry, "bundled", *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines()[-len(args):], expected)
        for args in (("-f", "other.yml", "logs"), ("logs", "--file=other.yml"),
                     ("--env-file", "other.env", "logs"), ("rm", "--project-directory", "other")):
            result = self.bash(entry, "bundled", *args)
            self.assertEqual(result.returncode, 64, result.stderr)
            self.assertIn("overrides are forbidden", result.stderr)
            self.assertEqual(result.stdout, "")

    def test_restore_preflight_failure_discards_only_plaintext(self):
        self.copy("scripts/restore.sh", "scripts/installer/restore-work.sh", "scripts/installer/restore-private.sh")
        self.recovery_stubs()
        self.stub("scripts/spaceworks-repository.sh", "configure_release_repository() { return 0; }")
        self.stub("scripts/restore-database-ops.sh", "confirm_external_replace() { return 0; }")
        self.stub("scripts/restore-database-identity.sh", "prove_restore_database() { return 0; }")
        self.stub("scripts/installer/capacity.sh", "require_operation_capacity() { return 0; }")
        self.stub("bin/docker", '[[ "$1" == inspect || "$1 $2" == "image inspect" ]] || exit 90; echo fixture-image')
        self.stub("scripts/spaceworks-compose.sh", """
            case "$*" in
              *'backup_control describe '*) echo '{"archive_id": "abcdef", "kind": "reset", "requested_by": 1}' ;;
              *'backup_control export-archive '*) echo encrypted > "$TEST_WORK/archive.tar.age" ;;
              *'cat > '*) name="${!#}"; cat > "$TEST_WORK/${name##*/}" ;;
              *'age -d'*) echo plaintext > "$TEST_WORK/archive.tar" ;;
              *'backup_control preflight '*) echo preflight-refused ;;
              *'ps -a -q'*) echo backend-fixture ;;
              *) exit 90 ;;
            esac
            """)
        restore_id = "11111111-2222-3333-4444-555555555555"
        work = self.root / "ops/work" / f"restore-{restore_id}"
        (work / "bundle").mkdir(parents=True)
        (work.parent / "age-identity.txt").touch()
        (work / "bundle/database.dump").touch()
        (work / "swap-journal.jsonl").write_text("keep this", encoding="utf-8")
        self.env["TEST_WORK"] = work.as_posix()
        self.env["SPACEWORKS_RECOVERY_CODE_ROOT"] = self.root.as_posix()
        self.stub("bin/mkdir", MKDIR_STUB)
        result = self.bash("scripts/restore.sh", restore_id)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Restore preflight failed before extraction.", result.stderr)
        self.assertEqual(sorted(path.name for path in work.iterdir()), ["archive.tar.age", "swap-journal.jsonl"])

    def test_restore_copies_a_custom_identity_into_the_work_dir_and_removes_it(self):
        restore_id = "11111111-2222-3333-4444-555555555555"
        for age_exit, preflight in ((0, "preflight-refused"), (1, "preflight-ok")):
            with self.subTest(age_exit=age_exit):
                self.setUp()
                self.copy("scripts/restore.sh", "scripts/installer/restore-work.sh", "scripts/installer/restore-private.sh")
                self.recovery_stubs()
                self.stub("scripts/spaceworks-repository.sh", "configure_release_repository() { return 0; }")
                self.stub("scripts/restore-database-ops.sh", "confirm_external_replace() { return 0; }")
                self.stub("scripts/restore-database-identity.sh", "prove_restore_database() { return 0; }")
                self.stub("scripts/installer/capacity.sh", "require_operation_capacity() { return 0; }")
                self.stub("bin/docker", '[[ "$1" == inspect || "$1 $2" == "image inspect" ]] || exit 90; echo fixture-image')
                self.stub("scripts/spaceworks-compose.sh", f"""
                    case "$*" in
                      *'backup_control describe '*) echo '{{"archive_id": "abcdef", "kind": "reset", "requested_by": 1}}' ;;
                      *'backup_control export-archive '*) echo encrypted > "$TEST_WORK/archive.tar.age" ;;
                      *'cat > '*) printf '%s\\n' "$@" > "$TEST_TMP/writer-args"
                                  name="${{!#}}"; cat > "$TEST_WORK/${{name##*/}}" ;;
                      *'age -d'*) printf '%s\\n' "$@" > "$TEST_TMP/age-args"
                                  [[ -f "$TEST_WORK/identity" ]] && cp "$TEST_WORK/identity" "$TEST_TMP/seen-identity"
                                  echo plaintext > "$TEST_WORK/archive.tar"; exit {age_exit} ;;
                      *'backup_control preflight '*) echo {preflight} ;;
                      *'backup_control pause '*) exit 0 ;;
                      *'ps -a -q'*) echo backend-fixture ;;
                      *) exit 90 ;;
                    esac
                    """)
                work = self.root / "ops/work" / f"restore-{restore_id}"
                (work / "bundle").mkdir(parents=True)
                key = self.root / "keys/platform-age.txt"
                key.parent.mkdir()
                key.write_text("AGE-SECRET-KEY-FIXTURE\n", encoding="utf-8")
                self.env["BACKUP_AGE_IDENTITY_FILE"] = self.bash_path(key)
                self.env["TEST_WORK"] = work.as_posix()
                self.env["SPACEWORKS_RECOVERY_CODE_ROOT"] = self.root.as_posix()
                self.stub("bin/mkdir", MKDIR_STUB)
                result = self.bash("scripts/restore.sh", restore_id)
                self.assertEqual(result.returncode, 1, result.stderr)
                args = (self.root / "tmp/age-args").read_text(encoding="utf-8").splitlines()
                self.assertEqual(args[args.index("-i") + 1], f"/var/lib/spaceworks/ops/work/restore-{restore_id}/identity")
                # line-install-02-r4 F1: the runtime user writes the copy from stdin; root does not.
                writer = (self.root / "tmp/writer-args").read_text(encoding="utf-8").splitlines()
                self.assertIn("--role", writer)
                self.assertEqual(writer[writer.index("--role") + 1], "management")
                self.assertEqual(writer[-1], f"/var/lib/spaceworks/ops/work/restore-{restore_id}/identity")
                self.assertEqual((self.root / "tmp/seen-identity").read_text(encoding="utf-8"), "AGE-SECRET-KEY-FIXTURE\n")
                self.assertFalse((work / "identity").exists())
                self.assertTrue(key.is_file())

    def test_root_restore_sets_identity_owner_without_following_a_planted_symlink(self):
        # line-install-02-r3 F1: $WORK is writable by the running uid-10001 containers, so a root
        # chown of a file inside it must not dereference a symlink swapped in after the copy.
        restore_id = "11111111-2222-3333-4444-555555555555"
        self.copy("scripts/restore.sh", "scripts/installer/restore-work.sh", "scripts/installer/restore-private.sh")
        self.recovery_stubs()
        self.stub("bin/id", "echo 0")
        self.stub("bin/chown", 'printf "%s\\n" "$*" >> "$TEST_TMP/chown-args"')
        self.stub("scripts/spaceworks-repository.sh", "configure_release_repository() { return 0; }")
        self.stub("scripts/restore-database-ops.sh", "confirm_external_replace() { return 0; }")
        self.stub("scripts/restore-database-identity.sh", "prove_restore_database() { return 0; }")
        self.stub("scripts/installer/capacity.sh", "require_operation_capacity() { return 0; }")
        self.stub("bin/docker", '[[ "$1" == inspect || "$1 $2" == "image inspect" ]] || exit 90; echo fixture-image')
        self.stub("scripts/spaceworks-compose.sh", """
            case "$*" in
              *'backup_control describe '*) echo '{"archive_id": "abcdef", "kind": "reset", "requested_by": 1}' ;;
              *'backup_control export-archive '*) echo encrypted > "$TEST_WORK/archive.tar.age" ;;
              *'cat > '*) name="${!#}"; cat > "$TEST_WORK/${name##*/}" ;;
              *'age -d'*) exit 1 ;;
              *'backup_control pause '*) exit 0 ;;
              *'ps -a -q'*) echo backend-fixture ;;
              *) exit 90 ;;
            esac
            """)
        work = self.root / "ops/work" / f"restore-{restore_id}"
        (work / "bundle").mkdir(parents=True)
        key = self.root / "keys/platform-age.txt"
        key.parent.mkdir()
        key.write_text("AGE-SECRET-KEY-FIXTURE\n", encoding="utf-8")
        self.env["BACKUP_AGE_IDENTITY_FILE"] = self.bash_path(key)
        self.env["TEST_WORK"] = work.as_posix()
        self.env["SPACEWORKS_RECOVERY_CODE_ROOT"] = self.root.as_posix()
        self.stub("bin/mkdir", MKDIR_STUB)
        result = self.bash("scripts/restore.sh", restore_id)
        self.assertEqual(result.returncode, 1, result.stderr)
        calls = (self.root / "tmp/chown-args").read_text(encoding="utf-8").splitlines()
        # line-install-02-r4 F1 supersedes the -h: root no longer creates or chowns the key
        # copy at all (the runtime user writes it), so the only chown is the one hand-over.
        self.assertEqual([call for call in calls if call.endswith("/identity")], [], calls)
        self.assertEqual(len(calls), 1, calls)
        self.assertTrue(calls[0].startswith("-R 10001:10001 "), calls)
        self.assertTrue(calls[0].endswith(f"/ops/work/restore-{restore_id}"), calls)

    def test_root_chowns_inside_the_shared_work_dir_never_follow_symlinks(self):
        # import-backup.sh stops at the capacity stub in its harness, so pin its chowns by source.
        for name in ("scripts/restore.sh", "scripts/import-backup.sh"):
            source = (ROOT / name).read_text(encoding="utf-8")
            calls = re.findall(r"\bchown\b[^\n;]*", source)
            self.assertTrue(calls, name)
            for call in calls:
                with self.subTest(script=name, call=call):
                    self.assertRegex(call, r"^chown -[hR] 10001:10001 ")

    WORK_WRITE = re.compile(
        r'(?:>{1,2}\s*|\b(?:cp|install|tee|mv|ln|touch)\b[^\n|;&]*)"?\$\{?'
        r"(?:WORK|ARCHIVE|PLAIN|BUNDLE|JOURNAL|CONTROL_RECORD|DESTRUCTIVE_MARKER)\b")

    def test_root_writes_into_the_work_dir_all_precede_its_hand_over(self):
        # line-install-02-r4 F1: once uid 10001 owns $WORK it can plant a symlink under any name
        # there, and a root cp/install/redirect would write through it to a host path.
        for name in ("scripts/import-backup.sh", "scripts/restore.sh"):
            lines = (ROOT / name).read_text(encoding="utf-8").splitlines()
            handover = [i for i, line in enumerate(lines) if 'chown -R 10001:10001 "$WORK"' in line]
            self.assertEqual(len(handover), 1, name)
            for number, line in enumerate(lines[handover[0] + 1:], handover[0] + 2):
                with self.subTest(script=name, line=number):
                    self.assertIsNone(self.WORK_WRITE.search(line), line)
        # Sourced helpers run after the hand-over in full.
        for name in ("scripts/restore-database-ops.sh", "scripts/installer/restore-work.sh",
                     "scripts/installer/import-environment.sh"):
            source = (ROOT / name).read_text(encoding="utf-8")
            with self.subTest(helper=name):
                self.assertIsNone(self.WORK_WRITE.search(source))
                # A bind of $WORK is resolved on the host, through any symlink swapped in for it.
                self.assertNotIn('-v "$WORK:', source)

    def import_harness(self, owner_uid):
        self.copy("scripts/import-backup.sh")
        self.recovery_stubs()
        self.stub("bin/id", "echo 0")
        self.stub("bin/stat", f"""case "$2" in %d:%i) exec /usr/bin/stat "$@";; %u) echo {owner_uid};; *) exit 90;; esac""")
        for tool in ("cp", "install"):
            self.stub(f"bin/{tool}", f'printf "{tool} %s %s\\n" "$PWD" "$*" >> "$TEST_TMP/events"; exec /usr/bin/{tool} "$@"')
        self.stub("bin/chown", 'printf "chown %s\\n" "$*" >> "$TEST_TMP/events"')
        self.stub("scripts/spaceworks-compose.sh", 'printf "compose %s\\n" "$*" >> "$TEST_TMP/events"; exit 1')
        self.stub("scripts/installer/import-environment.sh",
                  IMPORT_PRIVATE_STUB + "rollback_import_environment() { return 0; }")
        self.stub("scripts/installer/capacity.sh", "require_operation_capacity() { return 0; }")
        (self.root / "ops/work").mkdir(parents=True)
        (self.root / ".env").write_text("SECRET_KEY='target-secret'\n", encoding="utf-8")
        (self.root / "backup.tar.age").write_text("archive", encoding="utf-8")
        key = self.root / "keys/age.txt"
        key.parent.mkdir()
        key.write_text("AGE-SECRET-KEY-FIXTURE\n", encoding="utf-8")
        self.env["BACKUP_AGE_IDENTITY_FILE"] = "keys/age.txt"
        result = self.bash("scripts/import-backup.sh", "backup.tar.age", "admin")
        events_file = self.root / "tmp/events"
        events = events_file.read_text(encoding="utf-8").splitlines() if events_file.exists() else []
        return result, events

    def test_root_import_fills_the_work_dir_before_handing_it_to_the_container(self):
        # line-install-02-r4 F1: archive, key copy and target environment are all written while
        # $WORK is still root's own 0700 directory, through a cwd pinned to it; then one chown -R.
        result, events = self.import_harness(owner_uid=0)
        self.assertEqual(result.returncode, 1, result.stderr)
        handover = [i for i, event in enumerate(events) if event.startswith("chown -R 10001:10001 ")]
        self.assertEqual(len(handover), 1, events)
        work = events[handover[0]].removeprefix("chown -R 10001:10001 ")
        self.assertRegex(work, r"/ops/work/import-[A-Za-z0-9]{8}$")
        writes = [i for i, event in enumerate(events) if event.startswith(("cp ", "install "))]
        self.assertEqual(len(writes), 2, events)
        self.assertTrue(all(i < handover[0] for i in writes), events)
        # line-install-02-r5 F4: the deployment .env never enters the uid-10001 workspace.
        self.assertFalse(any(".env" in event or "target.env" in event for event in events), events)
        for i, target in zip(writes, ("archive.tar.age", "import-identity"), strict=True):
            tool, cwd, arguments = events[i].split(" ", 2)
            self.assertEqual(cwd, work, events[i])
            self.assertTrue(arguments.endswith(f" {target}"), events[i])
        self.assertEqual([event.split(" ", 1)[0] for event in events[handover[0] + 1:]], ["compose"], events)
        self.assertIn(" age -d ", events[-1])
        # Cleanup still removes the work directory (and every secret copy in it) on failure.
        self.assertEqual(list((self.root / "ops/work").iterdir()), [])

    def test_root_import_refuses_a_work_dir_it_does_not_own(self):
        # A directory uid 10001 swapped in for $WORK is refused before anything is copied into it.
        result, events = self.import_harness(owner_uid=10001)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Could not prepare the private import directory.", result.stderr)
        self.assertEqual(events, [])
        self.assertEqual(list((self.root / "ops/work").iterdir()), [])

    def test_root_restore_never_writes_into_the_handed_over_work_dir(self):
        # line-install-02-r4 F1: the key copy and the destructive marker are written by the runtime
        # user from stdin, so root never opens a path inside $WORK. Both dumps that pg_restore reads
        # stay in root's own directory beside work/ (S1).
        restore_id = "11111111-2222-3333-4444-555555555555"
        self.copy("scripts/restore.sh", "scripts/installer/restore-work.sh", "scripts/restore-database-ops.sh",
                  "scripts/installer/restore-private.sh", "scripts/installer/verify-archive-dump.py")
        self.recovery_stubs()
        self.stub("bin/id", "echo 0")
        self.stub("bin/chown", 'printf "%s\\n" "$*" >> "$TEST_TMP/chown-args"')
        self.stub("bin/install", 'printf "%s\\n" "$*" >> "$TEST_TMP/install-args"')
        self.stub("bin/sync", "exit 0")
        self.stub("scripts/compose-deployment.sh", """
            deployment_services() { APP_SERVICE=backend; WORKER_SERVICES=(worker); }
            check_only_stored_keys() { :; }
            deployment_value() {
              case "$1" in SPACEWORKS_DATABASE) printf bundled ;; BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY) printf fixture-key ;; esac
            }
            """)
        self.stub("scripts/spaceworks-repository.sh", "configure_release_repository() { return 0; }")
        self.stub("scripts/restore-database-identity.sh", "prove_restore_database() { RESTORE_DATABASE=fixture_db; }")
        self.stub("scripts/installer/capacity.sh", "require_operation_capacity() { return 0; }")
        self.stub("bin/docker", """
            case "$1" in
              inspect|image) printf 'sha256:%064d\\n' 7 ;;
              run) cat > "$TEST_TMP/verified-manifest"; printf '%s\\n' "$BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY" > "$TEST_TMP/verify-key"
                   printf '%064d 1\\n' 5 ;;
              *) exit 90 ;;
            esac
            """)
        self.stub("scripts/spaceworks-compose.sh", """
            case "$*" in
              *'cat > '*) name="${!#}"; { printf via-container:; cat; } > "$TEST_WORK/${name##*/}" ;;
              *'backup_control describe '*) echo '{"archive_id": "abcdef", "kind": "reset", "requested_by": 1}' ;;
              *'backup_control export-archive '*) echo encrypted > "$TEST_WORK/archive.tar.age" ;;
              *'age -d'*) /usr/bin/cp "$TEST_WORK/identity" "$TEST_TMP/seen-identity"
                          echo plaintext > "$TEST_WORK/archive.tar" ;;
              *'backup_control preflight '*) echo preflight-ok ;;
              *'python - '*) printf m > "$TEST_WORK/bundle/manifest.json"; printf d > "$TEST_WORK/bundle/database.dump" ;;
              *'backup_control claim '*) echo claimed ;;
              *'backup_control quiesce '*) echo 0 ;;
              *'pg_dump '*) printf DUMP ;;
              *'backup_control export-control '*) exit 0 ;;
              *'backup_control stage '*) exit 1 ;;
              *'backup_control pause '*|*' stop '*|*' up -d '*) exit 0 ;;
              *'ps -a -q'*) echo backend-fixture ;;
              *) exit 90 ;;
            esac
            """)
        work = self.root / "ops/work" / f"restore-{restore_id}"
        (work / "bundle").mkdir(parents=True)
        key = self.root / "keys/platform-age.txt"
        key.parent.mkdir()
        key.write_text("AGE-SECRET-KEY-FIXTURE\n", encoding="utf-8")
        self.env["BACKUP_AGE_IDENTITY_FILE"] = self.bash_path(key)
        self.env["TEST_WORK"] = work.as_posix()
        self.env["SPACEWORKS_RECOVERY_CODE_ROOT"] = self.root.as_posix()
        self.stub("bin/mkdir", MKDIR_STUB)
        result = self.bash("scripts/restore.sh", restore_id)
        # The run stops at the db_restoring stage, after the marker and before anything destructive.
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual((self.root / "tmp/seen-identity").read_text(encoding="utf-8"),
                         "via-container:AGE-SECRET-KEY-FIXTURE\n")
        self.assertFalse((work / "identity").exists())
        private = self.root / "ops" / f"restore-{restore_id}"
        self.assertFalse((work / "pre-restore.dump").exists())
        self.assertEqual((private / "pre-restore.dump").read_text(encoding="utf-8"), "DUMP")
        self.assertEqual((private / "database.dump").read_text(encoding="utf-8"), "d")
        self.assertEqual((self.root / "tmp/verified-manifest").read_text(encoding="utf-8"), "m")
        self.assertEqual((self.root / "tmp/verify-key").read_text(encoding="utf-8"), "fixture-key\n")
        copies = [line for line in (self.root / "tmp/work-path-args").read_text(encoding="utf-8").splitlines()
                  if line.startswith("copy ")]
        self.assertEqual(len(copies), 1, copies)
        self.assertTrue(copies[0].endswith(f"/restore-{restore_id}/database.dump {5:064d} 1"), copies)
        self.assertEqual((work / "destructive-started").read_text(encoding="utf-8"), f"via-container:{restore_id}\n")
        self.assertFalse((self.root / "tmp/install-args").exists())
        calls = (self.root / "tmp/chown-args").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(calls), 1, calls)
        self.assertTrue(calls[0].startswith("-R 10001:10001 "), calls)

    def test_setup_refusal_names_the_stale_lock_and_safe_removal(self):
        self.copy("setup.sh", "scripts/installer/setup-lock.sh")
        self.stub("scripts/install-owner.sh", "require_install_owner() { return 0; }")
        self.stub("scripts/installer/compose-capabilities.sh", "probe_compose_capabilities() { return 0; }")
        for name in ("compose-deployment", "setup-host-orchestration", "spaceworks-repository",
                     "cleanup-run-once", "setup-proxy-config", "setup-questions"):
            self.stub(f"scripts/{name}.sh", ":")
        self.stub("bin/docker", "exit 0")
        (self.root / ".env").touch()
        lock = self.root / ".spaceworks-update.lock"
        lock.mkdir()
        result = self.bash("setup.sh")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(".spaceworks-update.lock", result.stderr)
        self.assertIn("rmdir --", result.stderr)
        self.assertTrue(lock.is_dir())

    def test_polling_retirement_preserves_operator_jobs_and_backs_up_crontab(self):
        self.copy("scripts/retire-update-polling.sh")
        self.env["SPACEWORKS_SYSTEMD_DIR"] = (self.root / "no-systemd").as_posix()
        self.stub("bin/crontab", 'if [[ "$1" == -l ]]; then cat crontab.fixture; else cat > crontab.updated; fi')
        result = self.bash("-c", """
            set -euo pipefail
            ROOT="$PWD"
            say() { printf '%s\\n' "$*"; }
            source scripts/retire-update-polling.sh
            printf '%s\\n' '# Space Works automatic production update' "0 6 * * 1 bash $ROOT/scripts/update.sh" \\
              "0 3 * * 0 bash $ROOT/scripts/update.sh --no-module-changes" "0 3 * * 0 echo $ROOT/scripts/deploy-from-request.sh" > crontab.fixture
            retire_update_polling
            """)
        self.assertEqual(result.returncode, 0, result.stderr)
        original = (self.root / "crontab.fixture").read_bytes()
        self.assertEqual((self.root / "crontab.updated").read_bytes(), b"".join(original.splitlines(keepends=True)[2:]))
        backup, = self.root.glob(".spaceworks-crontab.*")
        self.assertEqual(backup.read_bytes(), original)
        if os.name == "posix":
            self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
        self.assertIn("Saved the previous crontab at", result.stdout)
        self.assertIn("Removed retired crontab line: 0 6", result.stdout)

    def test_semver_lookup_reports_network_failure(self):
        entry = "scripts/installer/standalone-install.sh"
        self.copy(entry)
        self.stub("bin/uname", 'if [[ "$1" == -m ]]; then echo x86_64; else echo Linux; fi')
        self.stub("bin/docker", "exit 0")
        self.stub("bin/curl", '[[ "$*" == *"/releases?per_page=100" ]] || exit 91; exit 22')
        self.stub("bin/df", "printf 'header\\na b c 100000000\\n'")
        self.env["SPACEWORKS_DIR"] = "./new-install"
        result = self.bash(entry, "--version", "1.2.3")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Could not reach https://api.github.com", result.stderr)
        self.assertIn("rate limiting", result.stderr)
        self.assertNotIn("No published release was found", result.stderr)
        self.assertFalse((self.root / "new-install").exists())

    def switch_fixture(self):
        self.copy("scripts/switch-services.sh")
        self.copy("scripts/installer/env-file.sh")
        for name in ("setup-question-input", "setup-write-environment"):
            self.stub(f"scripts/{name}.sh", ":")
        for name in ("update-lock", "installer/setup-lock"):
            self.copy(f"scripts/{name}.sh")
        (self.root / "ops").mkdir(exist_ok=True)
        self.stub("scripts/installer/host-paths.sh", 'resolve_host_paths() { OPS_DIR="$ROOT/ops"; }')
        self.stub("scripts/compose-deployment.sh", "source scripts/installer/env-file.sh; refuse_unfinished_update() { :; }; check_only_stored_keys() { :; }")
        self.stub("scripts/install-owner.sh", "require_install_owner() { return 0; }")
        self.stub("scripts/installer/outside-checks.sh", 'run_outside_checks() { [[ "$TEST_FAIL" != probe ]]; }')
        (self.root / ".env").write_text("EMAIL_HOST_PASSWORD=retired-fixture\n", encoding="utf-8")

    def test_service_refusals_are_readable_without_a_terminal(self):
        self.switch_fixture()
        for component, message in (
            ("database", "Switching the database moves every record"),
            ("storage", "Storage holds your evidence photos"),
            ("unknown", "Usage: bash scripts/switch-services.sh"),
        ):
            result = self.bash("scripts/switch-services.sh", component)
            self.assertEqual(result.returncode, 64, result.stderr)
            self.assertIn(message, result.stderr)

    def test_switch_removes_previous_secrets_only_after_success(self):
        self.switch_fixture()
        # Load the actual switch functions without invoking the menu or a real tty.
        original = (self.root / "scripts/switch-services.sh").read_text(encoding="utf-8")
        functions = original.rsplit('case "$COMPONENT" in', 1)[0]
        self.stub("scripts/switch-test.sh", functions)
        # Like the real wrapper, refuse once the settings differ from what was applied.
        self.stub("scripts/spaceworks-compose.sh", "grep -q retired-fixture .env || exit 78; echo backend-fixture")
        self.stub("bin/docker", '[[ "$1" == inspect ]] || exit 90; echo backend-image')
        self.stub("scripts/apply-settings.sh", '[[ "$TEST_FAIL" != apply ]]')
        for failure in ("probe", "apply", ""):
            self.env["TEST_FAIL"] = failure
            result = self.bash("-c", """
                source scripts/switch-test.sh status
                rewrite_env EMAIL_HOST_PASSWORD
                echo EMAIL_HOST_PASSWORD=replacement >> .env
                apply_services
                """)
            backup = self.root / ".env.before-services"
            if failure:
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("Your previous settings are back", result.stderr)
                self.assertFalse(backup.exists())
                self.assertIn("retired-fixture", (self.root / ".env").read_text(encoding="utf-8"))
            else:
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("Done. Check the site", result.stdout)
                self.assertFalse(backup.exists())

    def test_an_installed_image_is_tested_without_a_download(self):
        """A service switch names the running image by its ID, which Docker cannot pull."""
        self.copy("scripts/installer/outside-checks.sh")
        self.stub("scripts/installer/probe-external.py", "")
        self.stub("scripts/installer/host-paths.sh", 'resolve_host_paths() { OPS_DIR="$ROOT/ops"; }')
        self.stub("bin/docker", 'echo "$1" >> docker.log; [[ "$1" == run || "${*: -1}" != sha256:* ]]')
        for image, calls in (("sha256:" + "a" * 64, ["run"]), ("example/backend:1", ["pull", "run"])):
            (self.root / "docker.log").unlink(missing_ok=True)
            self.env["HOST_CONFIG_IMAGE"] = image
            result = self.bash("-c", """
                ROOT="$PWD"; say() { :; }
                deployment_value() { [[ "$1" != EMAIL_HOST ]] || echo smtp.example.org; }
                source scripts/installer/outside-checks.sh
                run_outside_checks
                """)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((self.root / "docker.log").read_text(encoding="utf-8").split(), calls)

    def test_uninstall_errors_point_to_help(self):
        self.copy("scripts/uninstall.sh")
        self.stub("scripts/install-owner.sh", "require_install_owner() { return 0; }")
        for args, message in (
            (("--purge-local-data", "--confirm"), "--confirm needs a value."),
            (("--confirm", "--help"), "--confirm needs a value."),
            (("--purge",), "Unknown option: --purge."),
        ):
            result = self.bash("scripts/uninstall.sh", *args)
            self.assertEqual(result.returncode, 64, result.stderr)
            self.assertIn(message, result.stderr)
            self.assertIn("bash scripts/uninstall.sh --help", result.stderr)

    def test_post_health_update_failures_keep_new_release_and_retry_in_place(self):
        self.copy("scripts/update.sh")
        old, new = "1.0.0-main.1.aaaaaaaaaaaa", "1.0.0-main.2.bbbbbbbbbbbb"
        self.env["TEST_RELEASE"] = new
        self.copy("scripts/installer/env-file.sh")
        self.stub("scripts/install-owner.sh", "require_install_owner() { return 0; }")
        self.stub("scripts/spaceworks-repository.sh", """
            source scripts/installer/env-file.sh
            configure_release_repository() {
              SPACEWORKS_REPOSITORY=SpaceWorks-Labs/SpaceWorks
              MAKERSPACE_BACKEND_IMAGE=example/backend
            }
            alias_renamed_release_images() { :; }
            migrate_renamed_release_owner() { :; }
            """)
        self.stub("scripts/compose-deployment.sh", """
            deployment_services() { APP_SERVICE=backend; WORKER_SERVICES=(worker); IMAGE_SERVICES=(backend worker); }
            check_only_stored_keys() { :; }
            deployment_value() { return 0; }
            """)
        self.stub("scripts/installer/host-paths.sh", """
            resolve_host_paths() {
              OPS_DIR="$ROOT/ops"
              SPACEWORKS_HOST_STATE_DIR="$ROOT/host"
            }
            """)
        self.stub("scripts/update-lock.sh", "acquire_update_lock() { :; }; release_update_lock() { :; }")
        self.stub("scripts/update-rollback.sh", 'rollback_application_images() { echo rollback >> "$ROOT/actions"; }\n'
                  'record_applied_migrations() { :; }\n'
                  'check_data_before_update() { :; }\n'
                  'start_installed_release() { :; }\nexpire_unused_backup() { :; }\ncontinue_command() { echo installer-command; }')
        self.stub("scripts/update-release-bundle.sh", """
            refuse_release_downgrade() { :; }
            handoff_release_bundle() { :; }
            provision_update_recovery() { :; }
            update_recovery_ready() { :; }
            """)
        self.stub("scripts/installer/update-backup.sh", """
            require_applied_settings() { :; }
            create_update_backup() { backup_name=pre-update-fixture.dump; }
            remove_stale_snapshot_files() { :; }
            prepare_update_runtime() { :; }
            start_update_runtime() { echo deploy >> "$ROOT/actions"; }
            verify_running_release() { echo verified >> "$ROOT/actions"; }
            persist_verified_release() { echo revision >> "$ROOT/actions"; [[ "$TEST_FAILURE" != revision ]]; }
            """)
        self.stub("scripts/installer/update-rollback-state.sh", ":")
        self.stub("scripts/installer/update-resume.sh", """
            resume_interrupted_update() { :; }
            record_incoming_files() { :; }
            write_update_journal() { :; }
            keep_applied_settings() { :; }
            clear_update_journal() { :; }
            begin_update_migration() { :; }
            record_update_checkpoint() { :; }
            """)
        self.stub("scripts/installer/update-restore-release.sh", "save_release_rollback() { :; }")
        self.stub("scripts/installer/privileged-target.sh", """
            admit_privileged_target() {
              SPACEWORKS_PRIVILEGED_TARGET_NAME=fixture
              SPACEWORKS_PRIVILEGED_TARGET_OID=42
              SPACEWORKS_PRIVILEGED_TARGET_UUID=aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa
            }
            """)
        self.stub("scripts/installer/key-backfill.sh", "check_given_keys() { :; }; plan_key_backfill() { :; }; apply_key_backfill() { :; }")
        self.stub("scripts/install-host-bundle.sh", "prepare_host_bundle_snapshot() { :; }; install_staged_host_bundle() { :; }")
        self.stub("scripts/setup-write-environment.sh", "env_setting() { :; }; forward_installer_environment() { :; }")
        self.stub("scripts/setup-host-orchestration.sh", """
            install_producer_capability() { :; }
            ensure_station_pepper() { :; }
            ensure_restore_key() { echo "restore-key $1" >> "$ROOT/restore-key-calls"; }
            backfill_absent_continuity_keys() { :; }
            backfill_platform_staff_origin() { :; }
            refresh_compose_config() { :; }
            """)
        self.stub("scripts/installer/pre-h1.sh", "transition_pre_h1() { :; }")
        self.stub("scripts/retire-update-polling.sh", "retire_update_polling() { :; }")
        self.stub("scripts/retire-update-tombstone.sh", "retire_update_tombstone() { :; }")
        self.stub("scripts/update-proxy-edges.sh", "refresh_update_proxy_edges() { :; }")
        self.stub("scripts/cleanup-run-once.sh", "cleanup_run_once_jobs() { :; }")
        self.stub("scripts/installer/completion.sh", 'verify_full_host_completion() { echo host-verified >> "$ROOT/actions"; }')
        self.stub("scripts/installer/retention.sh", "seal_update_backups() { :; }; expire_recovery_batches() { :; }")
        self.stub("scripts/installer/retention-schedule.sh", """
            configure_retention_maintenance() {
              echo timer >> "$ROOT/actions"
              [[ "$TEST_FAILURE" != timer ]]
            }
            """)
        for name in ("scripts/module-selection.sh", "scripts/installer/update-options.sh",
                     "scripts/setup-question-input.sh", "scripts/installer/setup-state.sh", "scripts/select-main-release.py"):
            self.stub(name, ":")
        self.stub("bin/curl", "echo fixture-release")
        self.stub("bin/docker", "[[ $1 == pull ]]")
        self.stub("scripts/spaceworks-compose.sh", """
            case "$2" in
              exec) cat >/dev/null; echo "$TEST_RELEASE" ;;
              pull|stop|run) exit 0 ;;
              *) exit 90 ;;
            esac
            """)
        (self.root / ".env").touch()
        (self.root / ".git").mkdir()  # Select the source-install branch without a repository.
        marker = self.root / ".spaceworks-version"
        for failure in ("timer", "revision"):
            with self.subTest(failure=failure):
                marker.write_text(old, encoding="utf-8")
                (self.root / "actions").write_text("", encoding="utf-8")
                self.env["TEST_FAILURE"] = failure
                result = self.bash("scripts/update.sh")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(f"Release {new} is healthy.", result.stderr)
                self.assertIn("Retry with: installer-command", result.stderr)
                self.assertEqual(marker.read_text(encoding="utf-8").strip(), new, result.stderr)
                self.assertEqual((self.root / "restore-key-calls").read_text(encoding="utf-8").splitlines()[-1],
                                 "restore-key no-refresh")
                self.assertTrue((self.root / ".spaceworks-retention-pending").is_dir())
                self.assertEqual((self.root / "actions").read_text(encoding="utf-8").splitlines(),
                                 ["deploy", "verified", "host-verified", "revision"] + (["timer"] if failure == "timer" else []))
                self.env["TEST_FAILURE"] = ""
                retry = self.bash("scripts/update.sh")
                self.assertEqual(retry.returncode, 0, retry.stderr)
                self.assertIn(f"{new} is already installed and verified.", retry.stdout)
                self.assertFalse((self.root / ".spaceworks-retention-pending").exists())
                self.assertEqual((self.root / "actions").read_text(encoding="utf-8").splitlines()[-3:],
                                 ["verified", "revision", "timer"])
                self.assertEqual((self.root / "actions").read_text(encoding="utf-8").splitlines().count("deploy"), 1)

    # ---- line-install-02-r5 -------------------------------------------------------------

    RESTORE_ID = "11111111-2222-3333-4444-555555555555"

    def restore_harness(self, identity=None):
        """Restore up to a refused preflight; returns (result, work, age args, writer args)."""
        self.copy("scripts/restore.sh", "scripts/installer/restore-work.sh", "scripts/installer/restore-private.sh")
        self.recovery_stubs()
        self.stub("scripts/spaceworks-repository.sh", "configure_release_repository() { return 0; }")
        self.stub("scripts/restore-database-ops.sh", "confirm_external_replace() { return 0; }")
        self.stub("scripts/restore-database-identity.sh", 'prove_restore_database() { echo prove >> "$TEST_TMP/compose-calls"; }')
        self.stub("scripts/installer/capacity.sh", "require_operation_capacity() { return 0; }")
        self.stub("bin/docker", '[[ "$1" == inspect || "$1 $2" == "image inspect" ]] || exit 90; echo fixture-image')
        self.stub("scripts/spaceworks-compose.sh", """
            printf '%s\\n' "$*" >> "$TEST_TMP/compose-calls"
            case "$*" in
              *'backup_control describe '*) echo '{"archive_id": "abcdef", "kind": "reset", "requested_by": 1}' ;;
              *'backup_control export-archive '*) echo encrypted > "$TEST_WORK/archive.tar.age" ;;
              *'cat > '*) printf '%s\\n' "$@" > "$TEST_TMP/writer-args"; name="${!#}"; cat > "$TEST_WORK/${name##*/}" ;;
              *'age -d'*) printf '%s\\n' "$@" > "$TEST_TMP/age-args"; echo plaintext > "$TEST_WORK/archive.tar" ;;
              *'backup_control preflight '*) echo preflight-refused ;;
              *'backup_control pause '*) exit 0 ;;
              *'ps -a -q'*) echo backend-fixture ;;
              *) exit 90 ;;
            esac
            """)
        work = self.root / "ops/work" / f"restore-{self.RESTORE_ID}"
        (work / "bundle").mkdir(parents=True)
        if identity is not None:
            self.env["BACKUP_AGE_IDENTITY_FILE"] = identity
        self.env["TEST_WORK"] = work.as_posix()
        self.env["SPACEWORKS_RECOVERY_CODE_ROOT"] = self.root.as_posix()
        self.stub("bin/mkdir", MKDIR_STUB)
        result = self.bash("scripts/restore.sh", self.RESTORE_ID)

        def lines(name):
            path = self.root / "tmp" / name
            return path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        return result, work, lines("age-args"), lines("writer-args")

    def test_restore_default_identity_is_read_by_the_container_never_by_root(self):
        # r5 F1: ops/work/age-identity.txt is uid 10001's file; root passes its container path.
        (self.root / "ops/work").mkdir(parents=True)
        (self.root / "ops/work/age-identity.txt").write_text("AGE-SECRET-KEY-WORK\n", encoding="utf-8")
        result, work, age, writer = self.restore_harness()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Restore preflight failed before extraction.", result.stderr)
        self.assertEqual(age[age.index("-i") + 1], "/var/lib/spaceworks/ops/work/age-identity.txt")
        self.assertEqual(writer, [])
        self.assertFalse((work / "identity").exists())
        # r5 F2: the workspace is the only directory root creates, never bundle/.
        made = (self.root / "tmp/mkdir-args").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(made), 1, made)
        self.assertTrue(made[0].startswith("-p -- ") and made[0].endswith(f"/ops/work/restore-{self.RESTORE_ID}"), made)
        removals = (self.root / "tmp/work-path-args").read_text(encoding="utf-8").splitlines()
        self.assertIn(f"remove restore-{self.RESTORE_ID}/archive.tar", removals)
        self.assertIn(f"remove-tree restore-{self.RESTORE_ID}/bundle", removals)

    def test_restore_refuses_a_non_canonical_identity_before_any_container_call(self):
        for suffix in ("/x/../age-identity.txt", "/./age-identity.txt", "//age-identity.txt", None):
            with self.subTest(suffix=suffix):
                self.setUp()
                (self.root / "ops/work/x").mkdir(parents=True)
                (self.root / "ops/work/age-identity.txt").write_text("AGE-SECRET-KEY-WORK\n", encoding="utf-8")
                identity = "ops/work/age-identity.txt" if suffix is None else self.bash_path(self.root / "ops/work") + suffix
                result, _, _, _ = self.restore_harness(identity)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("The age identity file is missing or not canonical", result.stderr)
                self.assertFalse((self.root / "tmp/compose-calls").exists())

    @unittest.skipUnless(os.name == "posix", "Linux CI: a planted symlink in ops/work")
    def test_restore_never_copies_a_planted_identity_symlink_into_work(self):
        secret = self.root / "host-secret"
        secret.write_bytes(b"HOST-SHADOW-FIXTURE")
        (self.root / "ops/work").mkdir(parents=True)
        (self.root / "ops/work/age-identity.txt").symlink_to(secret)
        result, _, age, writer = self.restore_harness()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(age[age.index("-i") + 1], "/var/lib/spaceworks/ops/work/age-identity.txt")
        self.assertEqual(writer, [])
        for directory, _, files in os.walk(self.root / "ops/work"):
            for name in files:
                path = Path(directory) / name
                if not path.is_symlink():
                    self.assertNotIn(b"HOST-SHADOW-FIXTURE", path.read_bytes(), path)

    def test_import_default_identity_is_read_by_the_container_and_never_copied(self):
        self.copy("scripts/import-backup.sh")
        self.recovery_stubs()
        self.stub("bin/id", "echo 0")
        self.stub("bin/stat", """case "$2" in %d:%i) exec /usr/bin/stat "$@";; %u) echo 0;; *) exit 90;; esac""")
        for tool in ("cp", "install"):
            self.stub(f"bin/{tool}", f'printf "{tool} %s\\n" "$*" >> "$TEST_TMP/events"; exec /usr/bin/{tool} "$@"')
        self.stub("bin/chown", "exit 0")
        self.stub("scripts/spaceworks-compose.sh", 'printf "compose %s\\n" "$*" >> "$TEST_TMP/events"; exit 1')
        self.stub("scripts/installer/import-environment.sh",
                  IMPORT_PRIVATE_STUB + "rollback_import_environment() { return 0; }")
        self.stub("scripts/installer/capacity.sh", "require_operation_capacity() { return 0; }")
        (self.root / "ops/work").mkdir(parents=True)
        (self.root / "ops/work/age-identity.txt").write_text("AGE-SECRET-KEY-WORK\n", encoding="utf-8")
        (self.root / ".env").write_text("SECRET_KEY='target-secret'\n", encoding="utf-8")
        (self.root / "backup.tar.age").write_text("archive", encoding="utf-8")
        result = self.bash("scripts/import-backup.sh", "backup.tar.age", "admin")
        self.assertEqual(result.returncode, 1, result.stderr)
        events = (self.root / "tmp/events").read_text(encoding="utf-8").splitlines()
        self.assertFalse([event for event in events if event.startswith("install ")], events)
        age = [event for event in events if " age -d " in event]
        self.assertEqual(len(age), 1, events)
        self.assertIn(" -i /var/lib/spaceworks/ops/work/age-identity.txt ", age[0])
        self.assertEqual(list((self.root / "ops/work").iterdir()), [self.root / "ops/work/age-identity.txt"])
        # A non-canonical key path is refused before any copy or container call.
        (self.root / "tmp/events").unlink()
        self.env["BACKUP_AGE_IDENTITY_FILE"] = self.bash_path(self.root / "ops/work") + "/x/../age-identity.txt"
        result = self.bash("scripts/import-backup.sh", "backup.tar.age", "admin")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("The age identity is missing or not canonical.", result.stderr)
        self.assertFalse((self.root / "tmp/events").exists())

    def test_root_reads_the_identity_only_on_the_outside_ops_branch(self):
        # r5 F1 source guard: a key under ops/work is never opened by root.
        uses = re.compile(r'<\s*"\$IDENTITY_FILE"|\binstall\b[^\n]*"\$IDENTITY_FILE"')
        self.assertIsNone(uses.search((ROOT / "scripts/restore.sh").read_text(encoding="utf-8")))
        work = (ROOT / "scripts/installer/restore-work.sh").read_text(encoding="utf-8")
        self.assertEqual(len(uses.findall(work)), 1)
        body = work.split("stage_restore_identity() {", 1)[1].split("\n}\n", 1)[0]
        branch, outside = body.split("\n  else\n")
        self.assertIn('if [[ "$IDENTITY_FILE" == "$OPS_WORK_DIR/"* ]]; then', branch)
        self.assertIsNone(uses.search(branch))
        self.assertIsNotNone(uses.search(outside))
        for line in (ROOT / "scripts/import-backup.sh").read_text(encoding="utf-8").splitlines():
            if uses.search(line):
                self.assertIn('[[ "$IDENTITY_FILE" == "$OPS_WORK_DIR/"* ]] || install', line)

    WORK_OPERAND = re.compile(
        r'(?:\b(?:rm|mkdir|cp|install|mv|ln|touch|cat)\b[^\n|;&]*|[<>]\s*)'
        r'"?\$\{?(?:WORK\}?/|(?:ARCHIVE|PLAIN|BUNDLE|JOURNAL|CONTROL_RECORD|DESTRUCTIVE_MARKER)\b)')

    def test_root_touches_nothing_deeper_than_one_name_below_work(self):
        # r5 F2/F3: deletes, creates and reads below $WORK go through work_path only.
        for name in ("scripts/restore.sh", "scripts/import-backup.sh", "scripts/installer/restore-work.sh",
                     "scripts/restore-database-ops.sh", "scripts/installer/import-environment.sh"):
            lines = (ROOT / name).read_text(encoding="utf-8").splitlines()
            start = next((i for i, line in enumerate(lines) if line.startswith("WORK=")), 0)
            for number, line in enumerate(lines[start:], start + 1):
                if line.lstrip().startswith("#"):
                    continue
                with self.subTest(script=name, line=number):
                    self.assertIsNone(self.WORK_OPERAND.search(line), line)
        source = (ROOT / "scripts/restore-database-ops.sh").read_text(encoding="utf-8")
        self.assertNotIn("work_path", source)
        self.assertNotIn("ops/work", source.replace("uid-10001 workspace", ""))
        self.assertIn('mkdir -p -- "$WORK"\n', (ROOT / "scripts/restore.sh").read_text(encoding="utf-8"))

    def test_root_never_syncs_through_a_swappable_work_entry(self):
        # r6 F2: coreutils sync opens its operand (following a final link) before syncfs, so it
        # names root-owned OPS_DIR's own work entry, never restore-<id> or anything below it.
        derived = re.compile(r'\$\{?(?:WORK|ARCHIVE|PLAIN|BUNDLE|JOURNAL|CONTROL_RECORD|DESTRUCTIVE_MARKER)\b')
        self.assertIn('sync -f -- "$OPS_WORK_DIR"\n', (ROOT / "scripts/restore.sh").read_text(encoding="utf-8"))
        for name in ("scripts/restore.sh", "scripts/import-backup.sh", "scripts/installer/restore-work.sh",
                     "scripts/restore-database-ops.sh", "scripts/installer/import-environment.sh"):
            for number, line in enumerate((ROOT / name).read_text(encoding="utf-8").splitlines(), 1):
                if re.search(r'(?:^|[;&|(]\s*)sync\b', line.strip()):
                    with self.subTest(script=name, line=number):
                        self.assertIsNone(derived.search(line), line)

    def test_pg_restore_reads_only_the_root_only_dumps(self):
        # S1: pg_restore runs as the database superuser, so it never reads the app's workspace.
        self.copy("scripts/restore-database-ops.sh", "scripts/installer/restore-private.sh")
        for name in ("work", "restore"):
            folder = self.root / "ops" / (f"work/restore-{self.RESTORE_ID}/bundle" if name == "work" else f"restore-{self.RESTORE_ID}")
            folder.mkdir(parents=True)
            for dump in ("pre-restore.dump", "database.dump"):
                (folder / dump).write_text(f"{name}:{dump}", encoding="utf-8")
        script = """
            set -euo pipefail
            RESTORE_ID=11111111-2222-3333-4444-555555555555 RESTORE_DATABASE=fixture_db
            COMPOSE=(compose_stub)
            deployment_value() { [[ "$1" != SPACEWORKS_DATABASE ]] || printf bundled; }
            die() { echo "$*" >&2; exit 1; }
            OPS_DIR="$PWD/ops"
            compose_stub() { { printf '%s|' "${*: -1}"; cat; printf '\\n'; } >> "$TEST_TMP/compose"; }
            source scripts/installer/restore-private.sh
            source scripts/restore-database-ops.sh
            restore_db_rollback; restore_db_replace; restore_db_scratch_load spaceworks_restore_x
            rm -- "$PRE_DB"
            if restore_db_rollback; then exit 3; fi
            echo refused
            """
        result = self.bash("-c", script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "refused")
        received = (self.root / "tmp/compose").read_text(encoding="utf-8")
        self.assertEqual(received.count("restore:pre-restore.dump"), 1)
        self.assertEqual(received.count("restore:database.dump"), 2)
        self.assertNotIn("work:", received)

    def test_a_failed_snapshot_never_takes_the_snapshot_name(self):
        self.copy("scripts/installer/restore-private.sh")
        script = f"""
            set -euo pipefail
            OPS_DIR="$PWD/ops" RESTORE_ID={self.RESTORE_ID}
            mkdir -p ops; source scripts/installer/restore-private.sh; prepare_restore_private
            printf good | hold_restore_snapshot && publish_restore_snapshot; cat "$PRE_DB"
            if {{ printf half; exit 1; }} | hold_restore_snapshot && publish_restore_snapshot; then echo wrong; fi
            cat "$PRE_DB"
            """
        self.stub("bin/sync", "exit 0")
        result = self.bash("-c", script)
        self.assertEqual((result.returncode, result.stdout), (0, "goodgood"), result.stderr)

    def test_a_dump_without_a_valid_signature_is_refused_before_any_copy(self):
        self.copy("scripts/installer/restore-private.sh", "scripts/installer/verify-archive-dump.py")
        self.stub("bin/docker", "cat >/dev/null; exit 1")
        script = f"""
            OPS_DIR="$PWD/ops" RESTORE_ID={self.RESTORE_ID} RESTORE_SCRIPT_DIR="$PWD/scripts"
            deployment_value() {{ printf key; }}
            work_path() {{ printf '%s\\n' "$1" >> "$TEST_TMP/actions"; printf m; }}
            mkdir -p ops; source scripts/installer/restore-private.sh; prepare_restore_private
            if secure_archive_database id "sha256:{'a' * 64}"; then exit 3; fi
            [[ ! -e "$ARCHIVE_DB" ]] && cat "$TEST_TMP/actions"
            """
        result = self.bash("-c", script)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "read"), result.stderr)

    def test_continuity_is_never_installed_from_a_work_path(self):
        # r5 F4 source guard.
        for name in ("scripts/import-backup.sh", "scripts/installer/import-environment.sh"):
            source = (ROOT / name).read_text(encoding="utf-8")
            with self.subTest(script=name):
                self.assertNotIn("target.env", source)
                for call in re.findall(r"install_continuity_environment\s+(\S+)", source):
                    self.assertIn(call, ('"$CONTINUITY_ENV"', '"$IMPORT_PRIVATE/rollback.env"', '"$1"'))
        source = (ROOT / "scripts/import-backup.sh").read_text(encoding="utf-8")
        self.assertIn('installer/merge-continuity.py" "$IMPORT_PRIVATE/current.env" "$CONTINUITY_JSON" "$CONTINUITY_ENV"', source)

    def test_root_import_never_names_a_file_in_the_install_directory_itself(self):
        # S3: that directory belongs to a less trusted account, so root-files.py is the only way in.
        operand = re.compile(
            r'(?:\b(?:cp|install|mv|ln|touch|cat|mktemp|chmod)\b[^\n|;&]*|[<>]\s*)"?(?:\$\{?ROOT\}?/|\.env|\$\{?env_backup)')
        for name in ("scripts/import-backup.sh", "scripts/installer/import-environment.sh"):
            for number, line in enumerate((ROOT / name).read_text(encoding="utf-8").splitlines(), 1):
                if line.lstrip().startswith("#"):
                    continue
                with self.subTest(script=name, line=number):
                    self.assertIsNone(operand.search(line), line)

    def test_import_rollback_uses_the_recorded_topology_digest_and_a_complete_backup(self):
        self.copy("scripts/installer/import-environment.sh")
        self.stub("bin/docker", """
            printf '%s\\n' "${*: -4}" >> "$TEST_TMP/docker-calls"
            [[ "$*" != *' snapshot '* ]] || printf '%064d\\r\\n' 3
            [[ "$1" != inspect ]] || printf 'sha256:%064d\\n' 7
            """)
        self.stub("bin/python3", """
            case "$*" in
              *root-files.py*' read '*) [[ "${TEST_READ_FAILS:-}" != 1 ]] || { printf partial; exit 1; }
                                        cat "$ROOT_DIR/${!#}" ;;
              *root-files.py*' create '*|*root-files.py*' replace '*) cat > "$ROOT_DIR/${!#}" ;;
              *import-journal.py*) printf '%s\\n' "$*" >> "$TEST_TMP/journal-calls" ;;
            esac
            """)
        self.stub("scripts/installer/record-snapshot.py", "")
        self.stub("scripts/installer/retention.sh", "seal_recovery_batch() { :; }")
        self.stub("scripts/setup-host-orchestration.sh", "refresh_compose_config() { return 1; }")
        settings = self.root / ".env"
        settings.write_text("OLD=1\n", encoding="utf-8", newline="\n")
        script = """
            set -uo pipefail
            export ROOT_DIR="$PWD"; ROOT="$PWD" OPS_DIR="$PWD/ops" RESTORE_SCRIPT_DIR="$PWD/scripts"
            WORK="$OPS_DIR/work/import-abc"; APP_SERVICE=backend; WORKER_SERVICES=()
            compose_stub() { echo container; }; COMPOSE=(compose_stub)
            die() { echo "$*" >&2; exit 1; }
            mkdir -p "$WORK"; source scripts/installer/import-environment.sh; prepare_import_private
            CONTINUITY_ENV="$IMPORT_PRIVATE/merged.env"; echo NEW=1 > "$CONTINUITY_ENV"
            cp .env "$IMPORT_PRIVATE/current.env"
            if install_import_environment; then exit 3; fi
            grep -q NEW .env || exit 4
            if TEST_READ_FAILS=1 rollback_import_environment; then exit 5; fi
            grep -q NEW .env || exit 6
            rollback_import_environment >/dev/null || exit 7
            remove_import_private; ls "$OPS_DIR"
            """
        result = self.bash("-c", script.replace("TEST_READ_FAILS=1 rollback_import_environment",
                                                "(export TEST_READ_FAILS=1; rollback_import_environment)"))
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "work"), result.stderr)
        self.assertEqual(settings.read_text(encoding="utf-8"), "OLD=1\n")
        expected = f"{3:064d}"
        self.assertIn(f" {expected}", (self.root / "tmp/journal-calls").read_text(encoding="utf-8").splitlines()[0])
        self.assertIn(f"restore /ops import-abc {expected}",
                      (self.root / "tmp/docker-calls").read_text(encoding="utf-8").splitlines())

    def continuity_import(self, payload):
        """Run the import up to install_import_environment with a container continuity payload."""
        # The merge is the real one: without it every import stops before the keys are installed.
        self.copy("scripts/import-backup.sh", "scripts/installer/merge-continuity.py")
        self.recovery_stubs()
        self.stub("bin/id", "echo 0")
        self.stub("bin/stat", """case "$2" in %d:%i) exec /usr/bin/stat "$@";; %u) echo 0;; *) exit 90;; esac""")
        self.stub("bin/chown", "exit 0")
        self.stub("bin/python3", 'exec "$REAL_PYTHON" "$@"')
        self.env["REAL_PYTHON"] = sys.executable
        (self.root / "tmp/continuity.json").write_text(payload, encoding="utf-8")
        self.stub("scripts/spaceworks-compose.sh", """
            printf '%s\\n' "$*" >> "$TEST_TMP/compose-calls"
            case "$*" in
              *' age -d '*|*'preflight_backup_import'*) exit 0 ;;
              *'archive.tar '*'keys-env.json') cat > /dev/null ;;
              *'python - '*'keys-env.json') cat > "$TEST_TMP/continuity-stdin"; cat "$TEST_TMP/continuity.json" ;;
              *) exit 90 ;;
            esac
            """)
        self.stub("scripts/installer/import-environment.sh", IMPORT_PRIVATE_STUB + """
            install_import_environment() { cp -- "$CONTINUITY_ENV" "$TEST_TMP/installed.env"; return 1; }
            rollback_import_environment() { return 0; }
            """)
        self.stub("scripts/installer/capacity.sh", "require_operation_capacity() { return 0; }")
        (self.root / "ops/work").mkdir(parents=True)
        (self.root / "backup.tar.age").write_text("archive", encoding="utf-8")
        key = self.root / "keys/age.txt"
        key.parent.mkdir()
        key.write_text("AGE-SECRET-KEY-FIXTURE\n", encoding="utf-8")
        self.env["BACKUP_AGE_IDENTITY_FILE"] = "keys/age.txt"
        return self.bash("scripts/import-backup.sh", "backup.tar.age", "admin")

    @unittest.skipUnless(os.name == "posix", "Linux CI: merge-continuity.py writes with O_NOFOLLOW")
    def test_import_merges_only_validated_continuity_names(self):
        sys.path.insert(0, str(ROOT / "backend"))
        try:
            from cloud_contracts.continuity import CONTINUITY_KEYS
        finally:
            sys.path.pop(0)
        valid = {name: f"value-{name.lower()}" for name in CONTINUITY_KEYS}
        original = b"# comment\nMAKERSPACE_BACKEND_IMAGE='ghcr.io/owner/spaceworks-backend'\r\nSECRET_KEY='old'\nDEBUG=0\n"
        for label, payload, accepted in (
            ("valid", valid, True),
            ("extra", {**valid, "MAKERSPACE_BACKEND_IMAGE": "evil/image"}, False),
            ("newline", {**valid, "SECRET_KEY": "x\nSPACEWORKS_OPS_HOST_DIR=/etc"}, False),
        ):
            with self.subTest(label=label):
                self.setUp()
                (self.root / ".env").write_bytes(original)
                result = self.continuity_import(json.dumps(payload))
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual((self.root / ".env").read_bytes(), original)
                # The container receives only its validation program, never the target .env.
                stdin = (self.root / "tmp/continuity-stdin").read_bytes()
                self.assertIn(b"validate_continuity_secrets", stdin)
                self.assertNotIn(b"ghcr.io/owner", stdin)
                self.assertNotIn(b"'old'", stdin)
                self.assertEqual(list(self.root.glob(".env.import.*")), [])
                for directory, _, files in os.walk(self.root / "ops/work"):
                    self.assertNotIn("target.env", files)
                installed = self.root / "tmp/installed.env"
                if not accepted:
                    self.assertIn("cannot be represented safely", result.stderr)
                    self.assertFalse(installed.exists())
                    continue
                self.assertTrue(installed.exists(), result.stderr)
                lines = installed.read_bytes().split(b"\n")
                self.assertEqual(lines[:2], original.split(b"\n")[:2])
                self.assertEqual(lines[2], b"SECRET_KEY='value-secret_key'")
                self.assertEqual(lines[3], b"DEBUG=0")
                appended = [line.split(b"=", 1)[0].decode() for line in lines[4:] if line]
                self.assertEqual(appended, sorted(set(CONTINUITY_KEYS) - {"SECRET_KEY"}))

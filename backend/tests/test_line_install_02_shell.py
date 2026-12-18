"""Installer regressions using temporary deployments and stubbed host commands."""
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
BASH = shutil.which("bash")
if os.name == "nt" and (Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/bin/bash.exe").is_file():
    BASH = str(Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/bin/bash.exe")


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
        for name in names:
            dst = self.root / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, dst)

    def stub(self, name, body):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"#!/usr/bin/env bash\n{body}\n", encoding="utf-8", newline="\n")
        path.chmod(0o700)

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
        self.stub("scripts/installer/host-preflight.sh", "HOST_KIND=linux; missing=()")
        self.stub("scripts/installer/linux-dependencies.sh", ":")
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
        self.stub("scripts/installer/host-paths.sh", 'resolve_host_paths() { OPS_DIR="$ROOT/ops"; }')
        self.stub("scripts/compose-deployment.sh", "deployment_services() { APP_SERVICE=backend; WORKER_SERVICES=(worker); }")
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
        self.copy("scripts/restore.sh", "scripts/installer/restore-work.sh")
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
        self.stub("bin/mkdir", '[[ "$1" == -p && "$2" == */bundle && -d "$2" ]]')
        result = self.bash("scripts/restore.sh", restore_id)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Restore preflight failed before extraction.", result.stderr)
        self.assertEqual(sorted(path.name for path in work.iterdir()), ["archive.tar.age", "swap-journal.jsonl"])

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
        for name in ("compose-deployment", "setup-question-input", "setup-write-environment"):
            self.stub(f"scripts/{name}.sh", ":")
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
        self.stub("scripts/spaceworks-compose.sh", "echo backend-fixture")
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
                self.assertIn("your previous .env is back", result.stderr)
                self.assertIn("retired-fixture", backup.read_text(encoding="utf-8"))
                self.assertIn("retired-fixture", (self.root / ".env").read_text(encoding="utf-8"))
            else:
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("Done. Check the site", result.stdout)
                self.assertFalse(backup.exists())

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
        self.stub("scripts/install-owner.sh", "require_install_owner() { return 0; }")
        self.stub("scripts/spaceworks-repository.sh", """
            configure_release_repository() {
              SPACEWORKS_REPOSITORY=SpaceWorks-Labs/SpaceWorks
              MAKERSPACE_BACKEND_IMAGE=example/backend
            }
            """)
        self.stub("scripts/compose-deployment.sh", """
            deployment_services() { APP_SERVICE=backend; WORKER_SERVICES=(worker); IMAGE_SERVICES=(backend worker); }
            deployment_value() { return 0; }
            """)
        self.stub("scripts/installer/host-paths.sh", """
            resolve_host_paths() {
              OPS_DIR="$ROOT/ops"
              SPACEWORKS_HOST_STATE_DIR="$ROOT/host"
            }
            """)
        self.stub("scripts/update-lock.sh", "acquire_update_lock() { :; }; release_update_lock() { :; }")
        self.stub("scripts/update-rollback.sh", 'rollback_application_images() { echo rollback >> "$ROOT/actions"; }')
        self.stub("scripts/update-release-bundle.sh", """
            refuse_release_downgrade() { :; }
            handoff_release_bundle() { :; }
            provision_update_recovery() { :; }
            update_recovery_ready() { :; }
            """)
        self.stub("scripts/installer/update-backup.sh", """
            create_update_backup() { backup_name=pre-update-fixture.dump; }
            prepare_update_runtime() { :; }
            start_update_runtime() { echo deploy >> "$ROOT/actions"; }
            verify_running_release() { echo verified >> "$ROOT/actions"; }
            persist_verified_release() { echo revision >> "$ROOT/actions"; [[ "$TEST_FAILURE" != revision ]]; }
            """)
        self.stub("scripts/installer/update-rollback-state.sh", """
            check_update_backup_before_migration() { :; }
            checkpoint_migrated_release() { :; }
            """)
        self.stub("scripts/installer/update-restore-release.sh", "save_release_rollback() { :; }")
        self.stub("scripts/installer/privileged-target.sh", """
            admit_privileged_target() {
              SPACEWORKS_PRIVILEGED_TARGET_NAME=fixture
              SPACEWORKS_PRIVILEGED_TARGET_OID=42
              SPACEWORKS_PRIVILEGED_TARGET_UUID=aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa
            }
            """)
        self.stub("scripts/installer/key-backfill.sh", "plan_key_backfill() { :; }; apply_key_backfill() { :; }")
        self.stub("scripts/install-host-bundle.sh", "prepare_host_bundle_snapshot() { :; }; install_staged_host_bundle() { :; }")
        self.stub("scripts/setup-write-environment.sh", "env_setting() { :; }")
        self.stub("scripts/setup-host-orchestration.sh", """
            install_producer_capability() { :; }
            ensure_station_pepper() { :; }
            backfill_absent_continuity_keys() { :; }
            backfill_platform_staff_origin() { :; }
            refresh_compose_config() { :; }
            """)
        self.stub("scripts/installer/pre-h1.sh", "transition_pre_h1() { :; }")
        self.stub("scripts/installer/environment-continuity.sh", "forward_installer_environment() { :; }")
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
                self.assertIn(f"bash scripts/update.sh --version {new} --no-module-changes", result.stderr)
                self.assertEqual(marker.read_text(encoding="utf-8").strip(), new, result.stderr)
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

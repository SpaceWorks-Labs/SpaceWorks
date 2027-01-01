"""A key in the operator's shell never reaches the app: the settings file is the only source (P4 review F1).

Compose lets a value in the shell win over the settings file. An app that starts with such a key saves data that nobody
can read after its next start, so a key that differs is refused before anything starts, and the rest is kept back.
"""
import base64
import re
import shutil

import pytest

from tests.cloud.installer.clean_environment import KEYS
from tests.test_host_updater_behavior import BASH, host  # noqa: F401
from tests.test_update_interrupted import JOURNAL
from tests.update_harness import NEW, OLD, ROOT, Server, posix

pytestmark = pytest.mark.skipif(not BASH or not (ROOT / "scripts/update.sh").exists(), reason="requires bash and repository scripts")
NAMES = KEYS
MASTER = base64.urlsafe_b64encode(b"m" * 32).decode()


@pytest.fixture
def server(host):  # noqa: F811
    """A stopped server of an older release, whose Compose launcher still lets a key of the shell through."""
    server = Server(host, "SECRET_KEY=stored-secret\n")
    launcher = server.root / "scripts/spaceworks-compose.sh"
    text, dropped = re.subn(r"^.*SAVED_KEY_NAMES.*\n", "", launcher.read_text(encoding="utf-8"), flags=re.M)
    assert dropped == 1
    launcher.write_text(text, encoding="utf-8", newline="\n")
    fake = server.root / "bin/fake-compose"
    seen = f"env | grep -oE '^({'|'.join(NAMES)})=' >> \"$TEST_RECOVERY_DIR/keys-seen\" || true\n"
    fake.write_text(fake.read_text(encoding="utf-8").replace("\n", "\n" + seen, 1), encoding="utf-8", newline="\n")
    (server.root / "protected-recovery/writers-stopped").touch()
    (server.root / "compose.log").unlink(missing_ok=True)
    return server


def seen_keys(server):
    seen = server.root / "protected-recovery/keys-seen"
    return seen.read_text(encoding="utf-8") if seen.exists() else ""


def interrupted(server):
    """The journal of an update that was cut off after it had stopped the app."""
    copies = server.root / "backups/host-config-20260101T000000Z-1"
    copies.mkdir(parents=True)
    (copies / "files").write_text("")
    shutil.copy(server.settings, copies / "applied.env")
    (server.root / JOURNAL).write_text(
        f"1 stopped {OLD} {NEW} pre-update-20260101T000000Z-1.dump {copies.name} "
        "spaceworks|16384|1b4e28ba-2fa1-4d2e-8f1c-3d7a1e0f9b21\n", newline="\n")


def refused(server, result, name, value):
    assert result.returncode != 0 and name in result.stderr and "Nothing was changed" in result.stderr, result.stdout + result.stderr
    assert value not in result.stdout + result.stderr
    assert server.compose_log() == "" and server.version() == OLD
    assert not (server.root / ".spaceworks-update.lock").exists()


@pytest.mark.parametrize("options", [("--no-module-changes",), ("--rollback",), ("--modules-only", "--all-modules")],
                         ids=["update", "rollback", "modules"])
def test_another_key_is_refused_before_the_stopped_app_is_started(server, options):
    before = server.settings.read_bytes()
    result = server.bash(posix(server.stage / "scripts/update.sh"), *options, SPACEWORKS_SELECTED_BUNDLE_VERSION=NEW,
                         SECRET_KEY="another-secret-from-the-shell")
    refused(server, result, "SECRET_KEY", "another-secret-from-the-shell")
    assert server.settings.read_bytes() == before


@pytest.mark.parametrize("name, value", [("SECRET_KEY", "another-secret-from-the-shell"), ("PII_MASTER_KEY", MASTER)],
                         ids=["another-value", "not-stored"])
def test_the_rest_of_an_interrupted_update_takes_only_the_stored_keys(server, name, value):
    interrupted(server)
    refused(server, server.update(**{name: value}), name, value)
    assert (server.root / JOURNAL).exists()


def test_a_new_key_is_saved_and_no_started_program_gets_one_from_the_shell(server):
    """The old release starts first and the proof that no data needs another key comes later: until it is saved, the
    given key stays with the updater. A key that is exported empty counts as not given."""
    result = server.update(PII_MASTER_KEY=MASTER, ACCOUNT_PII_MASTER_KEY="", SECRET_KEY="stored-secret")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "The app is not running; starting release" in result.stdout and server.version() == NEW
    assert seen_keys(server) == ""
    saved = server.settings.read_text(encoding="utf-8")
    assert f"PII_MASTER_KEY={MASTER}\n" in saved and "SECRET_KEY=stored-secret\n" in saved
    assert re.search(r"^ACCOUNT_PII_MASTER_KEY='[\w-]{43}='$", saved, re.M)

    # The same release again adds nothing, so a key that the file does not hold is refused instead of forgotten.
    log = server.compose_log()
    again = server.update(HMAC_SECRET="another-secret-from-the-shell")
    assert again.returncode != 0 and "HMAC_SECRET" in again.stderr and server.compose_log() == log


@pytest.mark.parametrize("options", [("--no-module-changes",), ("--rollback",), ("--modules-only", "--all-modules")],
                         ids=["update", "rollback", "modules"])
def test_a_kms_or_backup_setting_that_only_the_shell_has_is_refused_before_anything_starts(server, options):
    """It was dropped without a word, and the server went on with a new local key (review F8)."""
    before = server.settings.read_bytes()
    given = {"PII_KEY_BROKER": "aws_kms", "PII_AWS_KMS_KEY_ID": "alias/only-in-the-shell", "BACKUP_AGE_RECIPIENT": "age1only-in-the-shell"}
    result = server.bash(posix(server.stage / "scripts/update.sh"), *options, SPACEWORKS_SELECTED_BUNDLE_VERSION=NEW, **given)
    refused(server, result, "BACKUP_AGE_RECIPIENT, PII_KEY_BROKER, PII_AWS_KMS_KEY_ID", "only-in-the-shell")
    assert server.settings.read_bytes() == before


def container(server, **values):
    """The app's container, as `docker inspect` shows it whether it runs or not."""
    lines = "".join(f"    echo '{name}={value}'\n" for name, value in values.items())
    docker = server.root / "bin/docker"
    docker.write_text(docker.read_text(encoding="utf-8").replace("\n", f"""
case "$*" in
  "ps -a -q "*service=backend*) echo app-container; exit 0 ;;
  "inspect --format {{{{range .Config.Env}}}}"*app-container)
    echo PATH=/usr/bin
{lines}    exit 0 ;;
esac
""", 1), encoding="utf-8", newline="\n")


@pytest.mark.parametrize("running", [True, False], ids=["running", "stopped"])
@pytest.mark.parametrize("stored", ["", "PII_KEY_BROKER=local\nBACKUP_AGE_RECIPIENT=age1other\n"], ids=["absent", "different"])
def test_a_value_that_only_the_container_has_stops_the_update(server, running, stored):
    """A service file gave it to the old app. The updater does not see it in its own shell."""
    container(server, PII_KEY_BROKER="aws_kms", BACKUP_AGE_RECIPIENT="age1from-a-service-file", ACCOUNT_PII_KEY_BROKER="local",
              TENANT_MIGRATION_AGE_RECIPIENT="")
    with server.settings.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(stored)
    server.record_settings()
    if running:
        (server.root / "protected-recovery/writers-stopped").unlink()
    (server.root / "compose.log").unlink(missing_ok=True)
    before = server.settings.read_bytes()
    result = server.update()
    assert result.returncode != 0, result.stdout
    assert "PII_KEY_BROKER, BACKUP_AGE_RECIPIENT. It came from" in result.stderr and "app-container" in result.stderr, result.stderr
    assert "aws_kms" not in result.stdout + result.stderr and "service-file" not in result.stdout + result.stderr
    assert " up " not in server.compose_log() and server.version() == OLD
    assert server.settings.read_bytes() == before


def test_a_container_that_agrees_with_the_settings_file_does_not_stop_the_update(server):
    container(server, PII_KEY_BROKER="local", ACCOUNT_PII_KEY_BROKER="local", PII_AWS_KMS_KEY_ID="", BACKUP_AGE_RECIPIENT="age1stored")
    with server.settings.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("BACKUP_AGE_RECIPIENT='age1stored'\n")
    server.record_settings()
    result = server.update()
    assert result.returncode == 0 and server.version() == NEW, result.stdout + result.stderr


def test_a_0_9_server_with_a_changed_recipient_goes_on_with_the_shown_commands(server):
    """It has no apply-settings.sh. The owner changed the file, and the app still has the old recipient (review F10)."""
    (server.root / "scripts/apply-settings.sh").unlink()
    container(server, BACKUP_AGE_RECIPIENT="age1old")
    with server.settings.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("BACKUP_AGE_RECIPIENT='age1new'\n")
    record = server.update()
    assert record.returncode != 0 and "init-host-orchestration.sh" in record.stderr and "apply-settings" not in record.stderr
    server.record_settings()  # what that command does
    before = server.settings.read_bytes()
    result = server.update()
    assert result.returncode != 0 and ": BACKUP_AGE_RECIPIENT. It came from" in result.stderr, result.stderr
    assert "apply-settings" not in result.stderr and server.settings.read_bytes() == before and server.version() == OLD
    start = result.stderr.strip().splitlines()[-1].partition(" && ")[2]
    (server.root / "compose.log").unlink(missing_ok=True)
    started = server.bash("-c", start)
    assert started.returncode == 0 and " up -d" in server.compose_log(), started.stderr
    docker = server.root / "bin/docker"  # the new container has the value of the file
    docker.write_text(docker.read_text(encoding="utf-8").replace("age1old", "age1new"), encoding="utf-8", newline="\n")
    done = server.update()
    assert done.returncode == 0 and server.version() == NEW, done.stdout + done.stderr


def position(name, text):
    script = (ROOT / name).read_text(encoding="utf-8")
    assert script.count(text) >= 1, (name, text)
    return script.index(text)


@pytest.mark.parametrize("name, lock, check, first_use", [
    ("setup.sh", "\nacquire_setup_lock ", "\nplan_key_backfill\n", "\nprepare_compose_wrapper\n"),
    ("scripts/update.sh", "\nacquire_update_lock\n", "\ncheck_given_keys\n", "\nif [[ \"$RELEASE_ROLLBACK\" == 1 ]]"),
    ("scripts/apply-settings.sh", "\nacquire_update_lock\n", "\ncheck_only_stored_keys ", "\nif [[ -n \"$CP_MODE\""),
    ("scripts/switch-services.sh", "  acquire_update_lock\n  refuse", "\n  check_only_stored_keys ", "\nundo_switch() {"),
    ("scripts/restore.sh", "\nflock -n 9 ", "\ncheck_only_stored_keys ", "\nprove_restore_database\n"),
    ("scripts/import-backup.sh", "\ndeployment_services\n", "\ncheck_file_only_names ", "\n\"${COMPOSE[@]}\" "),
])
def test_every_script_that_starts_the_app_looks_at_the_given_keys_first(name, lock, check, first_use):
    assert position(name, lock) < position(name, check) < position(name, first_use)

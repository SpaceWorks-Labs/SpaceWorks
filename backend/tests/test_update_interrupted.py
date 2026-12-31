"""An update that was killed goes on with the same command (aud-install-attack r4 F3).

The updater of the downloaded release is stopped at a named step as if the power had gone, so not even its
own cleanup runs, and is then started again in the same way. A stopped app answers no command here.
"""

import json

import pytest

from tests.test_host_updater_behavior import BASH, host  # noqa: F401
from tests.update_harness import NEW, OLD, ROOT, Server, windows_stand_ins

pytestmark = pytest.mark.skipif(not BASH or not (ROOT / "scripts/update.sh").exists(), reason="requires bash and repository scripts")
JOURNAL = ".spaceworks-update-pending"


@pytest.fixture
def server(host):  # noqa: F811
    return Server(host)


def kill(server, where, old=OLD):
    result = server.update(TEST_STOP=where)
    assert result.returncode == 137, result.stdout + result.stderr
    assert server.version() == old
    (server.root / ".spaceworks-update.lock/owner").write_text("999999 0\n")  # that process is gone


def finished(server, result):
    """The update is complete and --rollback would return to the untouched files of the old release."""
    assert result.returncode == 0, result.stdout + result.stderr
    assert server.version() == NEW
    assert (server.root / "VERSION").read_text(encoding="utf-8").strip() == "0.6.0"
    assert not (server.root / JOURNAL).exists()
    assert server.wrapper().returncode == 0
    record = json.loads((server.root / ".spaceworks-rollback.json").read_text(encoding="utf-8"))
    assert (record["prior"], record["target"]) == (OLD, NEW)
    snapshot = server.root / "backups" / record["host"]
    assert (snapshot / "VERSION").read_text(encoding="utf-8").strip() == "0.5.0"
    assert "stop_around" not in (snapshot / "scripts/install-host-bundle.sh").read_text(encoding="utf-8")
    return record


@pytest.mark.parametrize("where", ["after-install_staged_host_bundle", "before-refresh_compose_config"])
def test_killed_while_the_server_files_change(server, where):
    kill(server, where)
    assert (server.root / "VERSION").read_text(encoding="utf-8").strip() == "0.6.0"
    windows_stand_ins(server.root / "bin")  # only apply-settings.sh needs them
    refused = server.bash("scripts/apply-settings.sh")
    assert refused.returncode == 64 and "Run the update again first" in refused.stderr
    with server.settings.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("EMAIL_HOST=smtp.example.org\n")
    stopped = server.update()
    assert stopped.returncode != 0 and "not by the update: EMAIL_HOST\n" in stopped.stderr, stopped.stderr
    assert "SPACEWORKS_ACCEPT_CHANGES=1" in stopped.stderr and "smtp.example.org" not in stopped.stdout + stopped.stderr
    result = server.update(SPACEWORKS_ACCEPT_CHANGES="1")
    finished(server, result)
    assert "Putting back the server files" in result.stdout
    assert "EMAIL_HOST=smtp.example.org\n" in server.settings.read_text(encoding="utf-8")


@pytest.mark.parametrize("where", [
    "before-check_update_backup_before_migration", "after-check_update_backup_before_migration",
    "after-prepare_update_runtime", "after-start_update_runtime",
])
def test_killed_while_the_app_is_stopped(server, where):
    kill(server, where)
    first, = (server.root / "backups").glob("host-config-*")
    result = server.update()
    record = finished(server, result)
    assert "Finishing it now" in result.stdout and "not by the update" not in result.stderr
    assert record["host"] == first.name and list((server.root / "backups").glob("host-config-*")) == [first]
    assert "checkpoint" in record and "activity" not in record


@pytest.mark.parametrize("account", ["", f"ACCOUNT_PII_MASTER_KEY={'a' * 43}=\n"], ids=["account-key-added", "account-key-stored"])
@pytest.mark.parametrize("secret", ["abc$def-hand-made-key", '"abc$def-hand-made-key"'], ids=["bare", "double-quoted"])
def test_a_stored_key_that_only_compose_can_read_stops_no_update_when_none_is_given(host, secret, account):  # noqa: F811
    """Compose replaces "$def", so our scripts cannot know this key; the app runs with it (P4 review F6)."""
    server = Server(host, f"SECRET_KEY={secret}\n{account}")
    kill(server, "before-check_update_backup_before_migration")
    result = server.update()
    finished(server, result)
    assert "Finishing it now" in result.stdout
    saved = server.settings.read_text(encoding="utf-8")
    assert f"SECRET_KEY={secret}\n" in saved and "\nACCOUNT_PII_MASTER_KEY=" in saved


def test_an_update_that_only_added_its_own_settings_asks_nothing(server):
    kill(server, "after-refresh_compose_config")
    result = server.update()
    finished(server, result)
    assert "Putting back the server files" in result.stdout and "not by the update" not in result.stderr


def test_a_change_while_the_app_is_stopped_is_named_and_needs_a_yes(server):
    kill(server, "before-check_update_backup_before_migration")
    with (server.root / "docker-compose.prod.yml").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("# by hand\n")
    before = server.compose_log().count("orchestration-ready")
    stopped = server.update()
    assert stopped.returncode != 0 and "not by the update: docker-compose.prod.yml\n" in stopped.stderr, stopped.stderr
    assert "Traceback" not in stopped.stderr and "apply-settings" not in stopped.stderr
    assert server.version() == OLD and server.compose_log().count("orchestration-ready") == before
    finished(server, server.update(SPACEWORKS_ACCEPT_CHANGES="1"))


def test_an_update_killed_at_its_last_step_still_gives_its_copies_an_end(server):
    kill_at = server.update(TEST_STOP="before-seal_update_backups")
    assert kill_at.returncode == 137 and server.version() == NEW and (server.root / JOURNAL).exists()
    (server.root / ".spaceworks-update.lock/owner").write_text("999999 0\n")
    log = server.root / "docker.log"
    log.write_text("", encoding="utf-8")
    server.update()
    sealed = [line for line in log.read_text(encoding="utf-8").splitlines() if " updated " in line]
    assert len(sealed) == 1 and "retention-receipts.py" in sealed[0]
    assert sealed[0].count("/retention-root/backups/") == 3
    assert not (server.root / JOURNAL).exists()


def test_an_app_started_by_hand_in_between_makes_a_later_rollback_refuse(server):
    kill(server, "after-prepare_update_runtime")
    record = finished(server, server.update(TEST_APP_STARTED="2100-01-01T00:00:00Z"))
    assert record["activity"] is True and "checkpoint" not in record


def test_after_a_failed_update_the_next_one_starts_from_the_old_files(server):
    failed = server.update(TEST_STOP="fail-prepare_update_runtime")
    assert failed.returncode != 0 and f"Rollback complete: {OLD}" in failed.stdout, failed.stdout + failed.stderr
    old_files_are_back(server)
    finished(server, server.update())


def old_files_are_back(server):
    assert server.version() == OLD and not (server.root / JOURNAL).exists()
    assert (server.root / "VERSION").read_text(encoding="utf-8").strip() == "0.5.0"
    assert server.wrapper().returncode == 0
    assert server.compose_log().count("up -d orchestration-ready") <= 1  # no migration job of the old release


def test_a_failure_after_a_migration_keeps_the_site_closed_and_names_the_one_command(server):
    failed = server.update(TEST_STOP="fail-record_update_checkpoint", TEST_MIGRATES="1")
    assert failed.returncode != 0 and "Rollback complete" not in failed.stdout, failed.stdout + failed.stderr
    assert "The site stays closed" in failed.stdout
    command, = [line.strip() for line in failed.stdout.splitlines() if line.strip().startswith("curl ")]
    assert command.startswith("curl -fsSL ") and "SPACEWORKS_VERSION=0.6.0-main.2.bbbbbbbbbbbb " in command, command
    assert server.version() == OLD and (server.root / JOURNAL).read_text(encoding="utf-8").split()[1].startswith("migrating-")
    ups = [line for line in server.compose_log().splitlines() if " up -d --no-deps " in f" {line} "]
    assert not ups, ups  # nothing was started on the changed database
    finished(server, server.update())


@pytest.mark.parametrize("status, said", [("3", "did not pass"), ("1", "says nothing about your data")])
def test_a_check_that_refuses_or_cannot_run_stops_before_the_app_is_closed(server, status, said):
    failed = server.update(TEST_PREFLIGHT_FAILS=status)
    assert failed.returncode != 0 and said in failed.stderr, failed.stdout + failed.stderr
    assert "nothing was migrated" in failed.stderr and ("Change those entries" in failed.stderr) == (status == "3")
    log = server.compose_log()
    assert "bundled stop " not in log and "up -d orchestration-ready" not in log, log
    assert server.version() == OLD and not (server.root / JOURNAL).exists()
    assert (server.root / "VERSION").read_text(encoding="utf-8").strip() == "0.5.0"


def test_the_backup_of_a_run_that_stopped_before_any_change_expires(server):
    log = server.root / "docker.log"
    log.write_text("", encoding="utf-8")
    assert server.update(TEST_PULL_FAILS="1").returncode != 0
    sealed = [line for line in log.read_text(encoding="utf-8").splitlines() if "retention-receipts.py" in line]
    assert len(sealed) == 1 and " rolled_back " in sealed[0] and "/retention-root/backups/pre-update-" in sealed[0], sealed


def test_a_failed_download_says_that_nothing_changed(server):
    before = server.settings.read_bytes()
    failed = server.update(TEST_PULL_FAILS="1")
    assert failed.returncode != 0 and "Nothing was changed" in failed.stderr, failed.stderr
    assert "run the same command again" in failed.stderr
    assert server.settings.read_bytes() == before and server.version() == OLD and not (server.root / JOURNAL).exists()


def test_a_damaged_journal_changes_nothing(server):
    before = server.settings.read_bytes()
    (server.root / JOURNAL).write_text("1 files ../../etc\n", encoding="utf-8")
    result = server.update()
    assert result.returncode != 0 and "record of the interrupted update is damaged" in result.stderr
    assert server.settings.read_bytes() == before and server.compose_log() == ""


def test_the_retired_tombstone_asks_nothing_and_a_hand_changed_server_file_is_named(host):  # noqa: F811
    server = Server(host, "TOMBSTONED_APPS=updates\n")
    kill(server, "after-install_staged_host_bundle")
    assert "TOMBSTONED_APPS=\n" in server.settings.read_text(encoding="utf-8")
    with (server.root / "docker-compose.prod.yml").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("# by hand\n")
    stopped = server.update(SPACEWORKS_ACCEPT_CHANGES="0")
    assert stopped.returncode != 0 and "not by the update: docker-compose.prod.yml\n" in stopped.stderr, stopped.stderr
    assert "will replace these" in stopped.stderr
    assert "# by hand" in (server.root / "docker-compose.prod.yml").read_text(encoding="utf-8")
    finished(server, server.update(SPACEWORKS_ACCEPT_CHANGES="1"))
    assert "# by hand" not in (server.root / "docker-compose.prod.yml").read_text(encoding="utf-8")

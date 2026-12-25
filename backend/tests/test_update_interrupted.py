"""An update that was killed goes on with the same command (aud-install-attack r4 F3).

The updater of the downloaded release is stopped at a named step as if the power had gone, so not even its
own cleanup runs, and is then started again in the same way. A stopped app answers no command here.
"""

import json

import pytest

from tests.test_host_updater_behavior import BASH, host  # noqa: F401
from tests.update_harness import NEW, OLD, ROOT, Server

pytestmark = pytest.mark.skipif(not BASH or not (ROOT / "scripts/update.sh").exists(), reason="requires bash and repository scripts")
JOURNAL = ".spaceworks-update-pending"


@pytest.fixture
def server(host):  # noqa: F811
    return Server(host)


def kill(server, where):
    result = server.update(TEST_STOP=where)
    assert result.returncode == 137, result.stdout + result.stderr
    assert server.version() == OLD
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
    refused = server.bash("scripts/apply-settings.sh")
    assert refused.returncode == 64 and "Run the update again first" in refused.stderr
    with server.settings.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("EMAIL_HOST=smtp.example.org\n")
    result = server.update()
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
    assert "Finishing it now" in result.stdout
    assert record["host"] == first.name and list((server.root / "backups").glob("host-config-*")) == [first]
    assert "checkpoint" in record and "activity" not in record


def test_an_app_started_by_hand_in_between_makes_a_later_rollback_refuse(server):
    kill(server, "after-prepare_update_runtime")
    record = finished(server, server.update(TEST_APP_STARTED="2100-01-01T00:00:00Z"))
    assert record["activity"] is True and "checkpoint" not in record


def test_after_a_failed_update_the_next_one_starts_from_the_old_files(server):
    failed = server.update(TEST_STOP="fail-prepare_update_runtime")
    assert failed.returncode != 0 and f"Rollback complete: {OLD}" in failed.stdout, failed.stdout + failed.stderr
    assert (server.root / JOURNAL).read_text(encoding="utf-8").split()[1] == "reverted"
    finished(server, server.update())


def test_a_damaged_journal_changes_nothing(server):
    before = server.settings.read_bytes()
    (server.root / JOURNAL).write_text("1 files ../../etc\n", encoding="utf-8")
    result = server.update()
    assert result.returncode != 0 and "record of the interrupted update is damaged" in result.stderr
    assert server.settings.read_bytes() == before and server.compose_log() == ""

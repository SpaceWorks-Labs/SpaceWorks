"""The update of a real 0.9.3 tree, stopped at each point, finished by running the NEW updater again.

The server files are those of the v0.9.3 tag; the download is this tree. ``Server.update`` runs the downloaded
updater, as the one-line installer does, which is what the printed command starts.
"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests import test_host_updater_behavior as behavior
from tests import update_harness
from tests.test_host_updater_behavior import ROOT, host  # noqa: F401 - the fixture
from tests.test_update_interrupted import JOURNAL, kill
from tests.update_harness import Server

TAG = "v0.9.3-main.29.c1f9518a5eed"
OLD = TAG[1:]
TARGET = "1.0.0-main.2.bbbbbbbbbbbb"
COMPOSE_CHECK = {"scripts/spaceworks-compose.sh", "scripts/validate-compose-wrapper.py",
                 "scripts/configure-compose-wrapper.py", "scripts/installer/host-paths.sh",
                 "scripts/installer/env-file.sh", "scripts/compose-deployment.sh", "scripts/spaceworks-repository.sh"}


def tagged(name):
    if shutil.which("git") is None:  # the test container has none; asked at import, so no crash either
        return None
    shown = subprocess.run(["git", "-C", str(ROOT), "show", f"{TAG}:{name}"], capture_output=True)
    return shown.stdout if shown.returncode == 0 else None


def manifest(text):
    return re.search(r"(?:HOST_BUNDLE_FILES|local files)=\((.*?)\n  \)", text, re.S)[1].split()


pytestmark = pytest.mark.skipif(
    tagged("VERSION") is None,
    reason="needs git and the v0.9.3 tag (GitHub runs it in release-rehearsal.yml, job host-tests)")


@pytest.fixture
def server(host, monkeypatch):  # noqa: F811
    root, environment = host
    monkeypatch.setattr(update_harness, "NEW", TARGET)
    monkeypatch.setattr(behavior, "NEW", TARGET)
    environment["TEST_RELEASE"] = TARGET
    environment["TEST_OLD_VERSION"] = OLD
    (root / ".spaceworks-version").write_text(OLD)
    (root / ".spaceworks-release.json").write_text(f'{{"release":"{OLD}","commit":"{OLD[-12:]}{"0" * 28}"}}')
    result = Server(host)
    (result.stage / "VERSION").write_text("1.0.0\n", encoding="utf-8", newline="\n")
    current = manifest((ROOT / "scripts/install-host-bundle.sh").read_text(encoding="utf-8"))
    old = manifest(tagged("scripts/install-host-bundle.sh").decode())
    # Except the Compose check: 0.9.3 runs it on the host against root-owned records that a test cannot make.
    for name in sorted({*current, *old} - COMPOSE_CHECK):
        content = tagged(name)
        if content is None:
            (root / name).unlink(missing_ok=True)
        else:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(content)
    result.record_settings()
    return result


def finished(server, result):
    assert result.returncode == 0, result.stdout + result.stderr
    assert server.version() == TARGET and not (server.root / JOURNAL).exists()
    assert (server.root / "VERSION").read_text(encoding="utf-8").strip() == "1.0.0"


@pytest.mark.parametrize("where", [
    "after-install_staged_host_bundle", "after-refresh_compose_config",
    "before-check_update_backup_before_migration", "after-prepare_update_runtime", "after-start_update_runtime",
])
def test_power_lost_at_each_point_then_the_new_updater_finishes(server, where):
    kill(server, where, OLD)
    finished(server, server.update())


def test_the_old_release_that_does_not_start_again_prints_a_command_that_works(server):
    failed = server.update(TEST_STOP="fail-prepare_update_runtime", TEST_OLD_START_FAILS="1")
    assert failed.returncode != 0 and "could not be started again" in failed.stdout, failed.stdout + failed.stderr
    command = [line.strip() for line in failed.stdout.splitlines() if line.strip().startswith("curl ")][-1]
    assert f"SPACEWORKS_VERSION={TARGET} " in command and command.endswith("sh -s -- --non-interactive")
    assert "scripts/update.sh" not in failed.stdout
    finished(server, server.update())  # the app is stopped and there is no journal: the old one is started first


def test_the_new_updater_in_the_folder_never_hands_back_to_the_old_one(server):
    kill(server, "after-refresh_compose_config", OLD)
    stopped = server.bash("scripts/update.sh", "--no-module-changes", SPACEWORKS_SELECTED_BUNDLE_VERSION=TARGET)
    assert stopped.returncode != 0 and "Do not use the updater among them" in stopped.stderr, stopped.stdout + stopped.stderr
    assert "install.sh | " in stopped.stdout and "orchestration-ready" not in server.compose_log()
    finished(server, server.update())

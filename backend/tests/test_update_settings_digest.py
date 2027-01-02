"""The updater and the settings digest (aud-install-attack r4 F1, F2).

Every Compose call compares the settings file with the digest recorded when it was last applied. The
updater may change the file itself only right before it makes a new record; a change by anybody else
stops it. These tests run the real updater, wrapper and check on a throwaway server.
"""

import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_host_updater_behavior import BASH, host  # noqa: F401
from tests.update_harness import NEW, OLD, ROOT, Server, script, windows_stand_ins

pytestmark = pytest.mark.skipif(not BASH or not (ROOT / "scripts/update.sh").exists(), reason="requires bash and repository scripts")

RENAMED = "SPACEWORKS_REPOSITORY=SpaceWorks-HQ/SpaceWorks\nMAKERSPACE_BACKEND_IMAGE=ghcr.io/spaceworks-hq/spaceworks-backend\n"


@pytest.fixture
def server(host):  # noqa: F811
    return Server(host, RENAMED)


@pytest.fixture
def applying(server):
    """For the tests that run apply-settings.sh; the updater tests keep the shell as it is."""
    windows_stand_ins(server.root / "bin")
    return server


def test_a_wrapper_call_never_changes_the_settings_it_checks(server):
    before = server.settings.read_bytes()
    result = server.wrapper()
    assert result.returncode == 0, result.stderr
    assert server.settings.read_bytes() == before
    assert server.wrapper().returncode == 0


def test_an_update_from_the_old_organisation_name_gets_past_the_release_choice(server):
    before = server.settings.read_bytes()
    result = server.update(TEST_FAILURE="backup")
    assert f"Updating {OLD} to {NEW}." in result.stdout, result.stderr
    assert "Cannot snapshot the database" in result.stderr
    assert server.settings.read_bytes() == before, "nothing was applied, so nothing may be saved"
    assert "repos/SpaceWorks-Labs/SpaceWorks/" in (server.root / "curl.log").read_text(encoding="utf-8")


def test_a_linux_server_installs_the_recovery_tools_of_the_new_release(applying):
    """On Linux the updater installs the recovery tools from the downloaded release before it changes anything."""
    if os.name == "nt":  # Git Bash answers "MINGW"; give the updater the answer a real server gives
        script(applying.root / "bin" / "uname", '[[ "$*" == -s ]] && { echo Linux; exit 0; }\nexec /usr/bin/uname "$@"\n')
    result = applying.update()
    assert result.returncode == 0, result.stderr
    assert NEW in (Path(applying.root / "protected-recovery" / "provisioned")).read_text(encoding="utf-8")


def test_a_finished_update_saves_the_new_names_and_their_new_digest(server):
    result = server.update()
    assert result.returncode == 0, result.stderr
    assert server.version() == NEW
    saved = server.settings.read_text(encoding="utf-8")
    assert "SPACEWORKS_REPOSITORY=SpaceWorks-Labs/SpaceWorks" in saved
    assert "MAKERSPACE_BACKEND_IMAGE=ghcr.io/spaceworks-labs/spaceworks-backend" in saved
    assert "spaceworks-hq" not in saved.lower()
    assert result.stderr.count("NOTICE:") == 2
    assert server.wrapper().returncode == 0


def test_the_installed_images_get_the_new_name_without_a_download(server):
    new = f"ghcr.io/spaceworks-labs/spaceworks-backend:{OLD}"
    result = server.update(TEST_FAILURE="backup", TEST_MISSING_IMAGES=new)
    assert f"Updating {OLD} to {NEW}." in result.stdout, result.stderr
    log = (server.root / "docker.log").read_text(encoding="utf-8")
    assert f"tag ghcr.io/spaceworks-hq/spaceworks-backend:{OLD} {new}\n" in log
    assert log.count("\ntag ") + log.startswith("tag ") == 1


def test_a_change_by_somebody_else_during_the_backup_stops_the_update(server):
    """The settings are compared again right before the updater writes them itself."""
    fake = server.root / "bin/fake-compose"
    text = fake.read_text(encoding="utf-8").replace(
        "case \"$*\" in\n  \"bundled stop",
        'case "$*" in\n  *"rollback-state.py backup "*) echo SOMEBODY=else >> "$SPACEWORKS_UPDATE_INSTALL_DIR/.env" ;;&\n  "bundled stop', 1)
    fake.write_text(text, encoding="utf-8", newline="\n")
    result = server.update()
    assert result.returncode != 0
    assert server.version() == OLD
    saved = server.settings.read_text(encoding="utf-8")
    assert "SOMEBODY=else" in saved and "SpaceWorks-HQ" in saved
    assert "stop backend" not in server.compose_log()


CHANGED = "The settings or a server file changed since they were last applied."


def shown_command(server, result, script_name="apply-settings.sh"):
    """The command in the message; it names the whole path, so that it works in every folder (r5 F4)."""
    message, _, command = result.stderr.strip().partition(" Run: ")
    assert message.endswith(CHANGED), result.stderr
    assert shlex.split(command)[-1] == server.environment["SPACEWORKS_UPDATE_INSTALL_DIR"] + "/scripts/" + script_name
    return command


def change_by_hand(server):
    with server.settings.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("EMAIL_HOST=smtp.example.org\n")


def test_a_wrapper_call_after_a_change_by_hand_says_what_to_run(server):
    change_by_hand(server)
    result = server.wrapper()
    assert result.returncode != 0
    assert result.stderr.startswith(CHANGED) and shown_command(server, result)
    server.settings.write_text("not a setting\n", encoding="utf-8")
    result = server.wrapper()
    assert result.returncode != 0 and "Traceback" not in result.stderr


def test_an_update_after_a_change_by_hand_says_the_same_and_changes_nothing(server):
    change_by_hand(server)
    before = server.settings.read_bytes()
    result = server.update()
    assert result.returncode != 0
    assert shown_command(server, result)
    assert "Start the app" not in result.stderr
    assert server.settings.read_bytes() == before and server.version() == OLD
    assert not list((server.root / "backups").glob("*"))
    # A 0.9.x server has no apply-settings.sh; its own script makes the record without the running app.
    (server.root / "scripts/apply-settings.sh").unlink()
    result = server.update()
    assert f"MAKERSPACE_IMAGE_TAG={OLD} bash " in shown_command(server, result, "init-host-orchestration.sh")


def test_the_shown_command_works_in_another_folder(applying, tmp_path):
    server = applying
    script(server.root / "bin/curl", "echo 200\n")
    change_by_hand(server)
    command = shown_command(server, server.wrapper())
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    result = server.bash("-c", f'cd "$1" && {command}', "bash", elsewhere.as_posix())
    assert result.returncode == 0, result.stdout + result.stderr
    assert server.wrapper().returncode == 0


def test_the_shown_command_is_quoted():
    source = "import runpy, sys; print(runpy.run_path(sys.argv[1])['refusal']('Compose configuration digest drifted.', 'bundled'))"
    result = subprocess.run(
        [sys.executable, "-c", source, str(ROOT / "scripts/validate-compose-wrapper.py")], capture_output=True, text=True,
        timeout=60, env={**os.environ, "SPACEWORKS_SHOWN_INSTALL_DIR": "/srv/our space"})
    assert result.stdout.strip() == CHANGED + " Run: bash '/srv/our space/scripts/apply-settings.sh'", result.stderr


def test_settings_are_applied_while_the_app_is_stopped(applying):
    """Container commands find no app here, as on a server whose app does not start with its settings."""
    server = applying
    script(server.root / "bin/curl", "echo 200\n")
    change_by_hand(server)
    result = server.bash("scripts/apply-settings.sh")
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"Starting release {OLD}" in result.stdout
    assert "bundled up -d --remove-orphans --pull never" in server.compose_log()
    assert server.wrapper().returncode == 0


@pytest.mark.parametrize("layer", ["saas", "build", "build-tls", "build-saas"])
def test_the_command_in_the_message_works_for_every_layer(applying, layer):
    """A server with a subdomain for each space, and one that builds its own images (r5 F1)."""
    server = applying
    script(server.root / "bin/curl", "echo 200\n")
    (server.root / ".spaceworks-layer").write_text(layer + "\n", encoding="utf-8")
    server.environment["SPACEWORKS_COMPOSE_LAYER"] = ""
    with server.settings.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("PLATFORM_DOMAIN=example.org\nPUBLIC_DOMAIN=example.org\n")
    refused = server.wrapper()
    assert refused.returncode != 0
    result = server.bash("-c", refused.stderr.strip().partition(" Run: ")[2])
    assert result.returncode == 0, result.stdout + result.stderr
    assert server.wrapper().returncode == 0


@pytest.mark.parametrize("left", [".spaceworks-import-pending.json", ".spaceworks-rollback-active", "restore"])
def test_an_app_that_an_unfinished_recovery_stopped_is_not_started(applying, left):
    server = applying
    if left == "restore":
        base = server.root / "bin/base-docker"
        base.write_text(base.read_text(encoding="utf-8").replace("\n", '\n[[ "$*" != *destructive-started* ]] || exit 3\n', 1),
                        encoding="utf-8", newline="\n")
    else:
        (server.root / left).write_text("x\n", encoding="utf-8")
    change_by_hand(server)
    result = server.bash("scripts/apply-settings.sh")
    assert result.returncode == 64, result.stderr
    assert "did not finish. Finish it first" in result.stderr
    assert server.compose_log() == "" and server.wrapper().returncode != 0

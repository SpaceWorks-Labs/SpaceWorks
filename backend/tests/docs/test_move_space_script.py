"""scripts/move-space.sh, the receiving side of a move (aud-docs-people r3 F1; decision 2294). No Docker: the app is a stand-in."""
import hashlib
import os
import shutil
import subprocess

import pytest

from tests.docs.test_people_docs import ROOT, read, section

BASH = shutil.which("bash")
ARCHIVE = b"encrypted\x00\r\nspace" * 500
DIGEST = hashlib.sha256(ARCHIVE).hexdigest()
APP = r'''printf '%s\n' "$*" | tr '\n' ' ' >> "$LOG"; echo >> "$LOG"
case "$*" in
  *"shell -c"*) printf 'noise\n%s\n' "${ADMIN:-MOVE-ADMIN=7}" ;;
  *'cat > "$1"'*) cat > "$COPY" ;;
  *' cat /var/lib/'*) [ -z "$NO_COPY" ] || exit 1; echo '[1]' ;;
  *stop_portable*) echo "Stopped"; exit "${FAIL:-0}" ;;
  *import_portable*) echo "Import 1234 (keep this number for --retry)"; exit "${FAIL:-0}" ;;
esac
'''


@pytest.fixture
def server(tmp_path):
    if not BASH:
        pytest.skip("bash is not installed")
    scripts = tmp_path / "scripts"
    (scripts / "installer").mkdir(parents=True)
    for name in ("move-space.sh", "compose-deployment.sh", "installer/env-file.sh"):
        shutil.copyfile(ROOT / "scripts" / name, scripts / name)
    (scripts / "install-owner.sh").write_bytes(b"require_install_owner() { :; }\n")
    (scripts / "spaceworks-compose.sh").write_bytes(APP.encode())
    (tmp_path / ".env").write_text("TENANT_MIGRATION_AGE_RECIPIENT='age1examplekey'\n")
    (tmp_path / "my move.tar.age").write_bytes(ARCHIVE)

    def run(*args, **env):
        done = subprocess.run([BASH, (scripts / "move-space.sh").as_posix(), *args], cwd=tmp_path, capture_output=True,
                              text=True, encoding="utf-8", timeout=60, stdin=subprocess.DEVNULL,
                              env={**os.environ, "LOG": (tmp_path / "log").as_posix(),
                                   "COPY": (tmp_path / "copy").as_posix(), **env})
        log = tmp_path / "log"
        return done, log.read_text(encoding="utf-8") if log.exists() else ""
    return run, tmp_path


def test_key_prints_only_the_key(server):
    done, _log = server[0]("key")
    assert (done.returncode, done.stdout) == (0, "age1examplekey\n"), done.stderr


@pytest.mark.parametrize("code", [DIGEST, DIGEST[:16], DIGEST[:16].upper() + "…"])
def test_import_hands_the_whole_file_to_the_app_and_cleans_up(server, code):
    run, folder = server
    done, log = run("import", "my move.tar.age", "--sha256", code, "--slug", "new-home")
    assert done.returncode == 0, done.stderr
    assert (folder / "copy").read_bytes() == ARCHIVE
    command = next(line for line in log.splitlines() if "import_portable_tenant_dump" in line)
    assert f"--sha256 {DIGEST} --actor-id 7 --slug new-home" in command
    assert "--archive /var/lib/spaceworks/ops/work/move-" in command
    assert " rm -f -- /var/lib/spaceworks/ops/work/move-" in log.splitlines()[-1]
    assert "Done." in done.stdout and (folder / "my move.tar.age").exists()


@pytest.mark.parametrize(("args", "says"), [
    ([], "Add --sha256"), (["--sha256", "0" * 16], "Copy it again"), (["--sha256", "abc"], "Add --sha256")])
def test_a_damaged_or_unchecked_file_is_never_imported(server, args, says):
    done, log = server[0]("import", "my move.tar.age", *args)
    assert done.returncode == 1 and says in done.stderr and log == ""


def test_a_stopped_import_says_how_to_go_on(server):
    done, log = server[0]("import", "my move.tar.age", "--sha256", DIGEST, FAIL="1")
    assert done.returncode == 1 and "add --retry" in done.stderr and "Import 1234" in done.stdout
    assert " rm -f -- " in log.splitlines()[-1]


def test_the_draft_is_saved_and_nothing_is_imported(server):
    run, folder = server
    done, log = run("import", "my move.tar.age", "--sha256", DIGEST, "--decisions-draft", "people.json")
    assert done.returncode == 0 and (folder / "people.json").read_text() == "[1]\n", done.stderr
    assert [line for line in log.splitlines() if "import_portable" in line and "--decisions-draft /var/lib/" not in line] == []
    assert "Nothing was imported" in done.stdout and "Done." not in done.stdout
    assert " rm -f -- " in log.splitlines()[-1]
    done, _log = run("import", "my move.tar.age", "--sha256", DIGEST, "--decisions-draft", "people.json")
    assert done.returncode == 1 and "already a file" in done.stderr
    assert (folder / "people.json").read_text() == "[1]\n"


def test_a_draft_that_cannot_be_written_is_said(server):
    for env in ({"FAIL": "1"}, {"NO_COPY": "1"}):
        done, _log = server[0]("import", "my move.tar.age", "--sha256", DIGEST, "--decisions-draft", "people.json", **env)
        assert done.returncode == 1 and "Nothing was imported" in done.stderr and "Fill in" not in done.stdout


def test_a_draft_takes_no_other_choice(server):
    done, log = server[0]("import", "my move.tar.age", "--sha256", DIGEST, "--decisions-draft", "p.json", "--slug", "x")
    assert done.returncode == 64 and "leave out the other choices" in done.stderr and log == ""


def test_several_superadmins_are_named(server):
    done, log = server[0]("import", "my move.tar.age", "--sha256", DIGEST, ADMIN="MOVE-ADMINS=ann, bob")
    assert done.returncode == 1 and "ann, bob" in done.stderr and "import_portable" not in log


@pytest.mark.parametrize("args", [["export"], ["import"], ["import", "a", "b"], ["import", "a", "--slgu", "x"], [],
                                  ["stop"], ["stop", "abc"], ["stop", "1" * 32, "--now"], ["stop", "1" * 32, "--confirm"],
                                  ["stop", "1" * 32, "--confirm", "forge", "--other-copy", "nowhere"]])
def test_wrong_use_shows_the_help(server, args):
    done, log = server[0](*args)
    assert done.returncode == 64 and "usage:" in done.stderr and log == ""


def test_stop_needs_no_file_and_passes_the_name_that_was_typed(server):
    number = "00000000-0000-0000-0000-000000000005"
    done, log = server[0]("stop", number)
    command = log.splitlines()[-1]
    assert done.returncode == 0 and f"stop_portable_import {number} --actor-id 7" in command, done.stderr
    assert "--confirm" not in command and "--other-copy" not in command
    done, log = server[0]("stop", number, "--confirm", "forge", "--other-copy", "file", FAIL="1")
    assert done.returncode == 1 and "Not finished" in done.stderr
    assert log.splitlines()[-1].strip().endswith("--confirm forge --other-copy file")


def test_the_script_uses_options_the_import_has():
    source = read("backend/apps/tenant_migration/management/commands/import_portable_tenant_dump.py")
    for option in ("--archive", "--sha256", "--actor-id", "--slug", "--decisions", "--decisions-draft", "--retry", "--no-activate"):
        assert f'"{option}"' in source and option in read("scripts/move-space.sh")


def test_a_move_is_exported_on_the_screen_and_imported_with_the_script():
    steps = section("docs/how-to/move-a-space.md", "Steps")
    for needed in ("bash scripts/move-space.sh key", "scp ", "bash scripts/move-space.sh import ", "--sha256",
                   "Self-host moves", "**Export…**", "**Download**", "**You should see**"):
        assert needed in steps, needed
    # The file of the portable dump command is refused by the import (decision 2294).
    assert "export_portable_tenant_dump" not in read("docs/how-to/move-a-space.md")

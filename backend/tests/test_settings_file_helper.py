"""scripts/installer/env-file.sh reads and writes the saved settings exactly as Docker Compose does.

Host scripts, scripts/bundled-database-url.py and the containers (through Compose) all read one
file. If any of them reads another value, a password works in one place and fails in the next.
"""

import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT / "scripts/installer/env-file.sh"
BASH = shutil.which("bash")
if os.name == "nt" and (Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/bin/bash.exe").is_file():
    BASH = str(Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/bin/bash.exe")
pytestmark = pytest.mark.skipif(BASH is None, reason="bash is required")

# Raw right-hand side in the file -> what Compose gives the container.
READ = {
    "plain": "plain",
    "": "",
    "''": "",
    '""': "",
    "'it\\'s'": "it's",
    "'\"quoted\"'": '"quoted"',
    "'a\\b'": "a\\b",
    "'a\\\\b'": "a\\\\b",
    "'$HOME ${X} #x'": "$HOME ${X} #x",
    "'closed' # note": "closed",
    '"two words"': "two words",
    '"say \\"hi\\""': 'say "hi"',
    '"back\\\\slash"': "back\\slash",
    '"tab\\tend"': "tab\tend",
    '"cost \\$5"': "cost $5",
    '"cost $$5"': "cost $5",
    "cost$$5": "cost$5",
    "bare # a comment": "bare",
    "bare#kept": "bare#kept",
    "it's": "it's",
    "trailing   ": "trailing",
    "a\\b": "a\\b",
    "postgres://u:p%40ss@db.example.org:5432/x?sslmode=require": "postgres://u:p%40ss@db.example.org:5432/x?sslmode=require",
}
# Compose would replace these from its own environment, or fail on them: refused, never guessed.
REFUSED = ("pa$word", '"pa${X}ss"', "'open", '"open', "'closed'tail")


def bash(script, cwd, *args, env=None):
    return subprocess.run([BASH, "--noprofile", "--norc", "-c", f'source "$HELPER"; {script}', "test", *args], cwd=cwd,
                          env={**os.environ, "HELPER": HELPER.as_posix(), "LC_ALL": "C.UTF-8", **(env or {})},
                          stdin=subprocess.DEVNULL, capture_output=True, timeout=60)


def url_helper():
    spec = importlib.util.spec_from_file_location("bundled_database_url", ROOT / "scripts/bundled-database-url.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(path, text):
    path.write_bytes(text.encode())
    return path


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_the_shell_reader_gives_the_value_compose_gives(tmp_path, newline):
    names = {f"VALUE_{index}": raw for index, raw in enumerate(READ)}
    write(tmp_path / "saved.conf", "".join(f"{name}={raw}{newline}" for name, raw in names.items()))
    result = bash('for name; do env_file_value "$name" saved.conf || exit; printf "\\0"; done', tmp_path, *names)
    assert result.returncode == 0, result.stderr
    assert result.stdout.decode().split("\0")[:-1] == list(READ.values())


def test_the_python_reader_agrees_with_the_shell_reader():
    module = url_helper()
    assert {raw: module.unquote(raw.strip()) for raw in READ} == READ
    for raw in REFUSED:
        with pytest.raises(RuntimeError, match="^POSTGRES_APP_PASSWORD "):
            module.unquote(raw, "POSTGRES_APP_PASSWORD")


@pytest.mark.parametrize("raw", REFUSED)
def test_a_value_that_compose_would_change_is_refused_with_the_remedy(tmp_path, raw):
    write(tmp_path / "saved.conf", f"SMTP={raw}\n")
    result = bash("env_file_value SMTP saved.conf", tmp_path)
    assert result.returncode == 65 and result.stdout == b""
    assert b"SMTP" in result.stderr and b"single quotes" in result.stderr
    # Compose reads these as another value: quotes around the written one would change it, for a key even fatally.
    changed = b"$" in result.stderr or b"escape code" in result.stderr
    assert (b"Write the value that the app uses now" in result.stderr) is changed


def compose_command():
    for command in (["docker", "compose"], ["docker-compose"]):
        if shutil.which(command[0]):
            try:
                if subprocess.run([*command, "version"], capture_output=True, timeout=30).returncode == 0:
                    return command
            except (OSError, subprocess.SubprocessError):
                continue
    return None


def test_the_expected_values_are_what_the_real_compose_cli_reads(tmp_path):
    command = compose_command()
    if command is None:
        pytest.skip("requires the Docker Compose CLI (config only; no daemon is contacted)")
    names = {f"SW_VALUE_{index}": raw for index, raw in enumerate(READ)}
    write(tmp_path / "saved.conf", "".join(f"{name}={raw}\n" for name, raw in names.items()))
    body = "".join(f"      {name}: ${{{name}}}\n" for name in names)
    write(tmp_path / "compose.yml", f"services:\n  probe:\n    image: busybox\n    environment:\n{body}")
    result = subprocess.run([*command, "-p", "settingsprobe", "--env-file", str(tmp_path / "saved.conf"), "-f",
                             str(tmp_path / "compose.yml"), "config", "--format", "json"], cwd=tmp_path, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr
    seen = json.loads(result.stdout)["services"]["probe"]["environment"]
    assert [seen[name].replace("$$", "$") for name in names] == list(READ.values())


def test_the_last_assignment_wins_and_export_or_spaces_are_understood(tmp_path):
    write(tmp_path / "saved.conf", "A=first\n  export  A = 'second'\n#A=comment\nAA=other\n")
    assert bash("env_file_value A saved.conf", tmp_path).stdout == b"second"
    assert bash("env_file_has A saved.conf && ! env_file_has B saved.conf", tmp_path).returncode == 0
    assert bash("env_file_value A missing.conf", tmp_path).stdout == b""


def test_an_update_replaces_in_place_appends_and_removes_in_one_rename(tmp_path):
    target = write(tmp_path / "saved.conf", "# note\nexport A='old'\nB=keep\nGONE=1\nA=again\nLAST=x")
    result = bash("env_file_update saved.conf \"A=it's new\" -GONE C=image", tmp_path)
    assert result.returncode == 0, result.stderr
    assert target.read_bytes() == b"# note\nA='it\\'s new'\nB=keep\nLAST=x\nC=image\n"
    assert [item.name for item in tmp_path.iterdir()] == ["saved.conf"]
    assert bash("env_file_value A saved.conf", tmp_path).stdout == b"it's new"


@pytest.mark.parametrize("read", ["cat() { head -c 9 saved.conf; return 1; }", "cat() { return 1; }"])
def test_a_read_that_breaks_off_never_replaces_the_settings(tmp_path, read):
    target = write(tmp_path / "saved.conf", "SECRET=keep\nA=1\nLAST=1\n")
    result = bash(f"{read}; env_file_update saved.conf A=2", tmp_path)
    assert result.returncode != 0 and b"The previous file is unchanged." in result.stderr
    assert target.read_bytes() == b"SECRET=keep\nA=1\nLAST=1\n"
    assert [item.name for item in tmp_path.iterdir()] == ["saved.conf"]


@pytest.mark.parametrize("fault", ["printf() { return 1; }", "sync() { return 1; }", "mv() { return 1; }", "chmod() { return 1; }"])
def test_a_failed_update_leaves_the_previous_file_whole(tmp_path, fault):
    target = write(tmp_path / "saved.conf", "SECRET=keep\nA=1\n")
    result = bash(f"{fault}; env_file_update saved.conf A=2", tmp_path)
    assert result.returncode != 0 and b"The previous file is unchanged." in result.stderr
    assert target.read_bytes() == b"SECRET=keep\nA=1\n"
    assert [item.name for item in tmp_path.iterdir()] == ["saved.conf"]


def test_a_failed_flush_is_not_hidden_by_a_flush_of_everything(tmp_path):
    target = write(tmp_path / "saved.conf", "SECRET=keep\nA=1\n")
    refuses_this_file = 'sync() { [[ "${2:-}" != *saved.conf.new.* && "${2:-}" != *.env.building.* ]]; }'
    result = bash(f"{refuses_this_file}; env_file_update saved.conf A=2", tmp_path)
    assert result.returncode != 0 and b"The previous file is unchanged." in result.stderr
    assert target.read_bytes() == b"SECRET=keep\nA=1\n"
    first = bash(f"{refuses_this_file}; die() {{ exit 9; }}; builder() {{ env_setting A one; }}; build_settings_file builder", tmp_path)
    assert first.returncode == 9 and [item.name for item in tmp_path.iterdir()] == ["saved.conf"]
    # A sync that knows no file names still works.
    assert bash("sync() { (($# == 0)); }; env_file_update saved.conf A=2", tmp_path).returncode == 0
    assert target.read_bytes() == b"SECRET=keep\nA=2\n"


def test_one_new_setting_is_saved_whole_or_not_at_all(tmp_path):
    target = write(tmp_path / "saved.conf", "SECRET=keep\n")
    result = bash("die() { exit 9; }; mv() { return 1; }; env_setting HOST_DIR /var/lib/ops saved.conf", tmp_path)
    assert result.returncode == 9 and target.read_bytes() == b"SECRET=keep\n"
    assert [item.name for item in tmp_path.iterdir()] == ["saved.conf"]


def test_a_settings_file_exported_by_the_operator_is_ignored(tmp_path):
    write(tmp_path / ".env", "SECRET=keep\n")
    other = write(tmp_path / "other.conf", "OTHER=1\n")
    script = """die() { exit 9; }; env_setting ONE 1; env_settings_append .env TWO=2
        builder() { source "$HELPER"; env_setting THREE 3; }
        mkdir new; cd new; build_settings_file builder"""
    result = bash(script, tmp_path, env={"SETTINGS_FILE": other.as_posix()})
    assert result.returncode == 0, result.stderr
    assert (tmp_path / ".env").read_bytes() == b"SECRET=keep\nONE='1'\nTWO='2'\n"
    assert (tmp_path / "new/.env").read_bytes() == b"THREE='3'\n" and other.read_bytes() == b"OTHER=1\n"


def test_only_our_own_scripts_choose_the_settings_file_that_is_read(tmp_path):
    for folder in ("install", "other", "passed", "new"):
        (tmp_path / folder).mkdir()
        write(tmp_path / folder / ".env", f"WHERE={folder}\n")
    (tmp_path / "new/.env").unlink()
    script = """die() { exit 9; }; ROOT="$PWD/install"; scripts="${HELPER%/installer/*}"
        source "$scripts/compose-deployment.sh"; source "$scripts/installer/host-paths.sh"
        deployment_value WHERE; echo; installer_env_value WHERE; echo
        SPACEWORKS_STATIC_ENV_FILE="$PWD/passed/.env"; deployment_value WHERE; echo
        builder() { env_setting WHERE building; source "$HELPER"; deployment_value WHERE; echo; }
        cd new; build_settings_file builder"""
    result = bash(script, tmp_path, env={"STATIC_ENV": (tmp_path / "other/.env").as_posix()})
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == [b"install", b"install", b"passed", b"building"]


@pytest.mark.parametrize("helper,start", [("install-owner.sh", "require_install_owner"), ("installer/restore-owner.sh", "require_restore_root")])
def test_a_started_script_works_on_the_settings_of_its_own_installation(tmp_path, helper, start):
    script = f"""ROOT=/srv/install; uname() {{ echo Other; }}; source "${{HELPER%/installer/*}}/{helper}"
        trap 'bash -c "echo \\$SPACEWORKS_STATIC_ENV_FILE"' EXIT; {start} script.sh"""
    result = bash(script, tmp_path, env={"SPACEWORKS_STATIC_ENV_FILE": "/srv/other/.env", "MSYS_NO_PATHCONV": "1",
                                         "MSYS2_ENV_CONV_EXCL": "*"})
    assert result.stdout.split() == [b"/srv/install/.env"], result.stderr


def test_every_script_that_people_start_takes_that_check():
    readers = {path for path in (ROOT / "scripts").glob("*.sh") if re.search(
        r'^source .*(compose-deployment|spaceworks-repository|host-paths)\.sh"', path.read_text(encoding="utf-8"), re.M)}
    # The launcher takes the file that a script passes to it; the other one is only ever loaded by others.
    readers -= {ROOT / "scripts/spaceworks-compose.sh", ROOT / "scripts/setup-host-orchestration.sh"}
    assert len(readers) >= 12
    for path in {*readers, ROOT / "setup.sh", ROOT / "scripts/installer/retention-run.sh"}:
        text = path.read_text(encoding="utf-8")
        assert re.search(r"^require_(install_owner|restore_root) ", text, re.M), path.name


HARD = ["a\\b", "end\\", "\\", "it\\'s", "\\'", "'\\", "a\\\\b\\\\", 'q"\\"', "two  words \\", "$HOME \\'${X} #x", " lead\\'",
        "x\\ #not-a-comment\\", "\\n\\t\\$5\\'", "#\\", '"\\', "p$$w\\", "it's $5 \"#1\" 100%", "tab\there\\"]


@pytest.mark.parametrize("write", ['env_setting NEW_VALUE "$NEW" saved.conf', 'env_file_update saved.conf "NEW_VALUE=$NEW"'])
def test_every_password_an_owner_may_type_reads_back_unchanged(tmp_path, write):
    """Backslash, quotes, $, # and spaces: the host scripts and Compose must see what was typed."""
    for value in HARD:
        write_target = tmp_path / "saved.conf"
        write_target.write_bytes(b"A=1\n")
        result = bash(f'die() {{ exit 9; }}; {write} && env_file_value NEW_VALUE saved.conf', tmp_path, env={"NEW": value})
        assert result.returncode == 0, (value, result.stderr)
        assert result.stdout.decode() == value
        raw = write_target.read_text(encoding="utf-8").splitlines()
        assert raw[0] == "A=1" and len(raw) == 2
        assert url_helper().unquote(raw[1].partition("=")[2].strip()) == value


def build(tmp_path, builder):
    """Run the first-settings writer around BUILDER with an outer EXIT trap, as setup has."""
    return bash(f"""set -euo pipefail
ROOT="$REPO_ROOT"; die() {{ echo "$*" >&2; exit 1; }}
trap 'echo lock-released' EXIT
builder() {{ {builder}
}}
build_settings_file builder""", tmp_path, env={"REPO_ROOT": ROOT.as_posix()})


@pytest.mark.parametrize("stop", ["env_setting B $'two\\nlines'", "exit 7", "false", "kill -KILL $$", ': > "$SETTINGS_FILE"',
                                  "mv() { return 1; }"])
def test_a_stopped_first_write_leaves_no_settings_file_and_the_next_run_completes(tmp_path, stop):
    stopped = build(tmp_path, f"env_setting A one; {stop}")
    assert stopped.returncode != 0
    assert not (tmp_path / ".env").exists()
    if "KILL" not in stop:
        assert not list(tmp_path.iterdir()) and b"lock-released" in stopped.stdout
    done = build(tmp_path, "env_setting A one; env_setting B 'it\\'\"'\"'s'")
    assert done.returncode == 0, done.stderr
    assert [item.name for item in tmp_path.iterdir()] == [".env"] and b"lock-released" in done.stdout
    assert bash("env_file_value B .env", tmp_path).stdout.decode() == "it\\'s"
    again = build(tmp_path, "env_setting A two")
    assert again.returncode != 0 and bash("env_file_value A .env", tmp_path).stdout == b"one"


@pytest.mark.parametrize("value", ["a\nB=2", "a\r"])
def test_a_value_that_cannot_be_stored_safely_changes_nothing(tmp_path, value):
    target = write(tmp_path / "saved.conf", "A=1\n")
    assert bash('env_file_update saved.conf "A=$NEW"', tmp_path, env={"NEW": value}).returncode != 0
    assert target.read_bytes() == b"A=1\n"


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes and links")
def test_an_update_keeps_the_mode_and_refuses_a_link(tmp_path):
    target = write(tmp_path / "saved.conf", "A=1\n")
    target.chmod(0o640)
    assert bash("env_file_update saved.conf A=2", tmp_path).returncode == 0
    assert target.stat().st_mode & 0o777 == 0o640
    (tmp_path / "link.conf").symlink_to(target)
    assert bash("env_file_update link.conf A=3", tmp_path).returncode != 0
    assert target.read_bytes() == b"A=2\n"


def test_no_other_script_parses_or_rewrites_the_settings_file_itself():
    """A second reader or writer is how two values for one setting came back before."""
    own = {"scripts/installer/env-file.sh"}
    # The piped bootstrap must work alone, and setup-host-orchestration hands one public key line on raw.
    allowed = {"scripts/installer/standalone-install.sh", "scripts/setup-host-orchestration.sh"}
    found = []
    for path in [ROOT / "setup.sh", *sorted((ROOT / "scripts").rglob("*.sh"))]:
        name = path.relative_to(ROOT).as_posix()
        if name in own | allowed or name == "scripts/dev.sh":
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("#", 1)[0] if line.lstrip().startswith("#") else line
            parses = any(tool in code for tool in ("sed -n \"s/^", "sed -n 's/^", "sed '/^", "sed -i", "awk -v key"))
            if (parses and ".env" in code) or ">> .env" in code or '>> "$ROOT/.env"' in code:
                found.append(f"{name}:{number}")
    assert found == []

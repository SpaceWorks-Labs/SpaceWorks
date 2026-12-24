"""`recover_superadmin` on a running server (superadmin-recovery F1, decision 2289), without a database."""
import re
import shutil
import subprocess
from io import StringIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.core.management import CommandError

from apps.accounts import superadmin_recovery
from apps.backup.management.commands import recover_superadmin as command

ROOT = Path(__file__).resolve().parents[3]
# On Windows plain "bash" can be the WSL stub, which cannot open these paths.
_GIT_BASH = Path("C:/Program Files/Git/bin/bash.exe")
BASH = str(_GIT_BASH) if _GIT_BASH.exists() else shutil.which("bash")
LINK = "https://space.example/security/not-me#signin=secret"


class Rows:
    def __init__(self, value):
        self.value = value

    def filter(self, **_kw):
        return self

    def values_list(self, *_a, **_kw):
        return self

    def first(self):
        return self.value


@pytest.fixture
def host(monkeypatch):
    state = SimpleNamespace(done=[], told=2, allowed=True)

    def assert_recoverable(user):
        if not state.allowed:
            raise superadmin_recovery.RecoveryRefused("Only an active platform superadmin.")

    def mode(value):
        monkeypatch.setattr(command.DeploymentRecoveryState, "objects", Rows(value))

    state.mode = mode
    mode("normal")
    monkeypatch.setattr(command, "User", SimpleNamespace(objects=Rows(SimpleNamespace(username="root", pk=1))))
    monkeypatch.setattr(superadmin_recovery, "assert_recoverable", assert_recoverable)
    monkeypatch.setattr(superadmin_recovery, "recover", lambda user: state.done.append(user.username) or LINK)
    monkeypatch.setattr(superadmin_recovery, "tell_superadmins", lambda user: state.told)
    return state


def run(**options):
    out, err = StringIO(), StringIO()
    command.Command(stdout=out, stderr=err).handle(
        **{"username": "root", "yes": False, "password": None, "reset_mfa": False, **options})
    return out.getvalue(), err.getvalue()


def test_the_right_name_prints_one_link_and_never_a_password(host, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda _prompt: "root")
    out, err = run()
    assert host.done == ["root"] and out.count(LINK) == 1 and "30 minutes" in out
    assert "One-time displayed password" not in out and err == ""


@pytest.mark.parametrize("typed", ["", "Root", "someone"])
def test_a_wrong_name_changes_nothing(host, monkeypatch, typed):
    monkeypatch.setattr("builtins.input", lambda _prompt: typed)
    with pytest.raises(CommandError, match="does not match. Nothing was changed"):
        run()
    assert host.done == []


def test_without_a_terminal_it_needs_yes(host, monkeypatch):
    def closed(_prompt):
        raise EOFError
    monkeypatch.setattr("builtins.input", closed)
    with pytest.raises(CommandError):
        run()
    assert host.done == []
    assert LINK in run(yes=True)[0]


def test_staff_and_members_are_refused_before_the_question(host, monkeypatch):
    host.allowed = False
    monkeypatch.setattr("builtins.input", lambda _prompt: pytest.fail("asked"))
    with pytest.raises(CommandError, match="Only an active platform superadmin"):
        run()


def test_a_password_is_refused_on_a_running_server(host):
    with pytest.raises(CommandError, match="changepassword"):
        run(yes=True, password="chosen")
    assert host.done == []


@pytest.mark.parametrize("mode", ["quiesced", "target_import", None])
def test_it_waits_for_a_running_restore(host, mode):
    host.mode(mode)
    with pytest.raises(CommandError, match="Nothing was changed"):
        run(yes=True)
    assert host.done == []


def test_it_says_when_nobody_could_be_told(host):
    host.told = 0
    assert "No e-mail could be sent" in run(yes=True)[1]


@pytest.mark.parametrize("site,staff,expected", [
    ("https://a.example/", ["https://b.example", "https://a.example"], "https://a.example"),
    ("https://a.example", ["https://b.example"], "https://b.example"), ("https://a.example", [], ""),
])
def test_the_link_uses_an_address_the_superadmin_may_sign_in_at(settings, site, staff, expected):
    settings.PUBLIC_APP_BASE_URL, settings.PLATFORM_STAFF_ORIGINS = site, staff
    assert superadmin_recovery.sign_in_origin() == expected


def test_nothing_but_the_command_can_start_it():
    users = [path.relative_to(ROOT).as_posix() for path in (ROOT / "backend/apps").rglob("*.py")
             if re.search(r"import superadmin_recovery|superadmin_recovery import", path.read_text(encoding="utf-8"))]
    assert users == ["backend/apps/backup/management/commands/recover_superadmin.py"]


@pytest.mark.skipif(BASH is None, reason="needs bash")
def test_the_host_wrapper_runs_the_command(tmp_path):
    scripts = tmp_path / "scripts"
    (scripts / "installer").mkdir(parents=True)
    for name in ("recover-superadmin.sh", "compose-deployment.sh", "installer/env-file.sh"):
        shutil.copyfile(ROOT / "scripts" / name, scripts / name)
    (scripts / "install-owner.sh").write_text("require_install_owner() { :; }\n", newline="\n")
    fake = scripts / "spaceworks-compose.sh"
    fake.write_text('#!/usr/bin/env bash\nprintf "%s\\n" "$*"\n', newline="\n")
    fake.chmod(0o755)
    (tmp_path / ".env").write_text("SPACEWORKS_RUN_FRONTEND=no\n")

    def call(*args):
        return subprocess.run([BASH, str(scripts / "recover-superadmin.sh"), *args], capture_output=True,
                              text=True, timeout=30, stdin=subprocess.DEVNULL)

    good = call("root", "--yes")
    assert good.returncode == 0, good.stderr
    assert good.stdout.strip().endswith(
        "--role management python manage.py recover_superadmin root --yes") and "run --rm --no-deps -T" in good.stdout
    for wrong in ((), ("--yes",), ("root", "--password"), ("root", "--yes", "x")):
        assert call(*wrong).returncode == 64

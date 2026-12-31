"""A service switch that is broken off leaves the settings of the running site (aud-install-attack r5 F3)."""

import time

import pytest

from tests.test_host_updater_behavior import BASH, host  # noqa: F401
from tests.update_harness import ROOT, Server

pytestmark = pytest.mark.skipif(not BASH or not (ROOT / "scripts/update.sh").exists(), reason="requires bash and repository scripts")


@pytest.fixture
def server(host):  # noqa: F811
    return Server(host, "EMAIL_HOST=mail.example.org\n")


def names(server):
    return {path.name for path in server.root.glob(".env*")} | {path.name for path in server.root.glob("storage-config/*")}


@pytest.mark.parametrize("end", ["kill -INT $$; sleep 5", "kill -HUP $$; sleep 5", "return 1"])
def test_a_switch_that_ends_during_its_test_puts_the_settings_back(server, end):
    facts = server.root / "storage-config/capabilities.json"
    facts.parent.mkdir()
    facts.write_text("before", encoding="utf-8")
    before = server.settings.read_bytes()
    result = server.switch_mail(f"echo new > storage-config/capabilities.json; {end}")
    assert result.returncode != 0
    assert "Your previous settings are back." in result.stderr
    assert server.settings.read_bytes() == before and facts.read_text(encoding="utf-8") == "before"
    assert names(server) == {".env", "capabilities.json"}
    assert not (server.root / ".spaceworks-update.lock").exists()
    assert server.wrapper().returncode == 0


def test_a_switch_waits_for_an_update_and_changes_nothing(server):
    lock = server.root / ".spaceworks-update.lock"
    lock.mkdir()
    before = server.settings.read_bytes()
    # The shell of this call is alive for as long as the switch runs.
    text = (server.root / "scripts/switch-services.sh").read_text(encoding="utf-8")
    functions = text.rsplit('case "$COMPONENT" in', 1)[0]
    (server.root / "scripts/switch-test.sh").write_text(functions + "rewrite_env EMAIL_HOST\n", encoding="utf-8", newline="\n")
    result = server.bash("-c", f'echo "$$ {int(time.time())}" > .spaceworks-update.lock/owner; bash scripts/switch-test.sh; exit $?')
    assert result.returncode != 0 and "Another update owns" in result.stderr
    assert server.settings.read_bytes() == before and names(server) == {".env"}
    assert (lock / "owner").exists()


def test_after_a_power_cut_the_old_settings_are_offered_and_the_new_ones_are_not_applied(server):
    before = server.settings.read_bytes()
    server.switch_mail("trap - EXIT; exit 137")  # not even the clean-up runs
    assert b"untested.example.org" in server.settings.read_bytes()
    (server.root / ".spaceworks-update.lock/owner").write_text("999999 0\n")
    refused = server.bash("scripts/apply-settings.sh")
    assert refused.returncode == 64 and "A service switch did not finish" in refused.stderr
    command = refused.stderr.partition("back, run: ")[2].partition(". To keep")[0]
    result = server.bash("-c", command)
    assert result.returncode == 0, result.stderr
    assert server.settings.read_bytes() == before and names(server) == {".env"}
    assert server.wrapper().returncode == 0


@pytest.mark.parametrize("saved, answers, expected", [
    ("EMAIL_PORT=465\nEMAIL_USE_TLS=False\nEMAIL_USE_SSL=True\n", "EMAIL_CHOICE=2 SMTP_PORT=587 SMTP_TLS=Y", ("587", "True", "False")),
    ("EMAIL_PORT=587\nEMAIL_USE_TLS=True\nEMAIL_USE_SSL=False\n", "EMAIL_CHOICE=2 SMTP_PORT=465 SMTP_TLS=N", ("465", "False", "True")),
    # Written before the app read EMAIL_USE_SSL: the line is missing.
    ("EMAIL_PORT=587\nEMAIL_USE_TLS=True\n", "EMAIL_CHOICE=2 SMTP_PORT=25 SMTP_TLS=N", ("25", "False", "False")),
    # Back to the mail settings of the staff console: nothing of the old server stays.
    ("EMAIL_PORT=465\nEMAIL_USE_TLS=False\nEMAIL_USE_SSL=True\n", "EMAIL_CHOICE=1", ("", "", "")),
], ids=["465-to-587", "587-to-465", "no-encryption", "console"])
def test_another_mail_server_brings_its_own_encryption(server, saved, answers, expected):
    with server.settings.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(saved)
    server.record_settings()
    text = (server.root / "scripts/switch-services.sh").read_text(encoding="utf-8").rsplit('case "$COMPONENT" in', 1)[0]
    # The questions and the restart are replaced; what lies between them writes the settings.
    (server.root / "scripts/switch-test.sh").write_text(text + f"""
open_question_terminal() {{ :; }}
ask_outside_email() {{ {answers}; SMTP_HOST=new.example.org SMTP_USER=u SMTP_PASSWORD=p SMTP_FROM=a@example.org SMTP_TEST=N; }}
apply_services() {{ for name in EMAIL_PORT EMAIL_USE_TLS EMAIL_USE_SSL; do
  printf '%s=%s=%s\\n' "$name" "$(env_file_value "$name" .env)" "$(env_file_raw "$name" .env | grep -c .)"; done > written; }}
switch_email
""", encoding="utf-8", newline="\n")
    result = server.bash("scripts/switch-test.sh")
    assert (server.root / "written").exists(), result.stdout + result.stderr
    written = (server.root / "written").read_text(encoding="utf-8").split()
    assert written == [f"{name}={value}={1 if value else 0}" for name, value in zip(
        ("EMAIL_PORT", "EMAIL_USE_TLS", "EMAIL_USE_SSL"), expected)], result.stderr

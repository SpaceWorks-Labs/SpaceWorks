"""line-messages-01-r5 F1: one shape rule for a set MESSAGING_RECIPIENT_HASH_KEY.

The backup archive writer refuses a key that is non-ASCII, shorter than 32 characters or holds a
backslash. Before this round nothing at runtime did, so a host could store STOPs under such a key
and then never back up again. The rule now lives in ``apps.integrations.messaging.hash_key``; the
archive check and the system check ``integrations.E002`` both call it, and the VPS installer's
shell copy is pinned to it here. Database-free.
"""
from pathlib import Path
import re
import shutil
import subprocess

from django.core.checks.registry import registry
import pytest

from apps.backup.continuity import validate_continuity_secrets
from apps.integrations.messaging import hash_key
from apps.integrations.messaging.checks import check_recipient_hash_key, check_recipient_hash_key_shape
from cloud_contracts import continuity as contract

ROOT = Path(__file__).resolve().parents[3]
INSTALLER = ROOT / "scripts/setup-write-environment.sh"
MALFORMED = ["short", "é" * 40, "k" * 40 + "\\"]
WELL_FORMED = ["", "aZ09" * 16]
# Every branch and the order between them: the first problem found is the one reported.
TABLE = [*MALFORMED, *WELL_FORMED, "a" * 31, "a" * 32, "\\" * 10, "é" + "\\" * 40, "x" * 31 + "é",
         "a" * 40 + "\\" + "b", "it's-a-key-with spaces-and-quotes-0123"]


def _archive(value):
    payload = {name: "" for name in contract.CONTINUITY_KEYS}
    payload.update(SECRET_KEY="source-django-key", MESSAGING_RECIPIENT_HASH_KEY=value)
    return payload


@pytest.mark.parametrize("debug", [True, False])
@pytest.mark.parametrize("value", MALFORMED)
def test_a_malformed_key_fails_the_check_whatever_debug_says(settings, debug, value):
    settings.DEBUG, settings.MESSAGING_RECIPIENT_HASH_KEY = debug, value
    (issue,) = check_recipient_hash_key_shape()
    assert issue.id == "integrations.E002"
    assert issue.msg == "MESSAGING_RECIPIENT_HASH_KEY is malformed."
    assert issue.hint == ("Use at least 32 ASCII characters without a backslash. Set it before any STOP "
                          "is recorded; afterwards it can never be changed.")
    # E001 is untouched: it speaks only about an unset key.
    assert check_recipient_hash_key() == []


@pytest.mark.parametrize("debug", [True, False])
@pytest.mark.parametrize("value", WELL_FORMED)
def test_an_empty_or_well_formed_key_passes(settings, debug, value):
    settings.DEBUG, settings.MESSAGING_RECIPIENT_HASH_KEY = debug, value
    assert check_recipient_hash_key_shape() == []


def test_the_shape_check_runs_without_deploy():
    assert check_recipient_hash_key_shape in registry.get_checks(include_deployment_checks=False)
    assert check_recipient_hash_key not in registry.get_checks(include_deployment_checks=False)


@pytest.mark.parametrize("value", TABLE)
def test_the_archive_and_the_check_apply_the_same_rule(settings, value):
    settings.MESSAGING_RECIPIENT_HASH_KEY = value
    flagged = bool(check_recipient_hash_key_shape())
    try:
        validate_continuity_secrets(_archive(value))
        refused = False
    except ValueError as error:
        assert str(error) == "The archived recipient hash key is malformed."
        refused = True
    assert flagged == refused == bool(hash_key.recipient_hash_key_problem(value))


def _shell_rule():
    text = INSTALLER.read_text(encoding="utf-8")
    match = re.search(r"^recipient_hash_key_problem\(\) \{\n.*?^\}\n", text, re.S | re.M)
    assert match, "scripts/setup-write-environment.sh lost recipient_hash_key_problem"
    return match.group(0)


def test_the_installer_mirror_names_the_same_reasons_and_minimum():
    body = _shell_rule()
    for reason in (hash_key.NOT_ASCII, hash_key.TOO_SHORT, hash_key.HAS_BACKSLASH):
        assert f"echo '{reason}'" in body
    assert f"< {hash_key.RECIPIENT_HASH_KEY_MIN_LENGTH} ))" in body
    # Both installer paths that write an operator-supplied key check all of them before the first write.
    text = INSTALLER.read_text(encoding="utf-8")

    def source(function):
        return re.search(rf"^{function}\(\) \{{\n.*?^\}}\n", text, re.S | re.M).group(0)

    assert 'refuse_malformed_recipient_hash_key "$name" "${!name}"' in source("check_supplied_continuity_keys")
    for function, write in (("write_continuity_keys", 'env_setting "$name"'),
                            ("backfill_absent_continuity_keys", "env_settings_append")):
        body = source(function)
        assert body.index("check_supplied_continuity_keys") < body.index(write)


def _bash():
    bash = shutil.which("bash")
    try:
        probe = bash and subprocess.run([bash, "-c", "printf ok"], capture_output=True, timeout=30)
    except OSError:
        return None
    return bash if probe and probe.stdout == b"ok" else None


def test_the_installer_mirror_gives_the_same_answer_as_python():
    bash = _bash()
    if not bash:
        pytest.skip("requires Bash")
    # The whole script goes through stdin (a quoted here-document keeps every byte), never argv:
    # Windows argv quoting would rewrite the backslashes under test.
    values = "".join(f"{value}\n" for value in TABLE)
    script = _shell_rule() + ('while IFS= read -r value; do\n'
                              '  printf "%s\\n" "$(recipient_hash_key_problem "$value")"\n'
                              f"done <<'VALUES'\n{values}VALUES\n")
    result = subprocess.run([bash, "-s"], input=script.encode("utf-8"), capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert result.stdout.decode("utf-8").split("\n")[:-1] == [
        hash_key.recipient_hash_key_problem(value) or "" for value in TABLE]

"""Hybrid installer "Sign-in" row (decision 949): Supabase Auth / Firebase Auth as an extra member sign-in.

Real bash, no Docker: the questionnaire records public identifiers in .env, the default writes
nothing, invalid values are refused, and setup seeds the provider through the idempotent command.
"""
import os
import re
import subprocess

import pytest

from tests.test_host_setup_questions_behavior import BASH, ROOT, question_tail, questionnaire

pytestmark = pytest.mark.skipif(not BASH, reason="requires bash")

SUPABASE = "https://abcd.supabase.co"
GATE = ["", "", "3", "api.example.org", "", "y", "1", "1", "1"]  # ... | gate=yes | database, Redis, email local
TAIL = ["", "Test Organization", "My Lab", "", ""]


def bash(script, **env):
    return subprocess.run([BASH, "-c", "set -uo pipefail\nsource scripts/installer/outside-services.sh\n" + script],
                          cwd=ROOT, env={**os.environ, **env}, text=True, capture_output=True, timeout=30)


@pytest.mark.parametrize("kind,value,ok", [
    ("supabase_url", SUPABASE, True), ("supabase_url", SUPABASE + "/", True),
    ("supabase_url", "http://abcd.supabase.co", False), ("supabase_url", SUPABASE + "/rest/v1", False),
    ("supabase_url", "https://user:pw@abcd.supabase.co", False),
    ("firebase_project", "my-project-42", True), ("firebase_project", "My Project", False),
    ("firebase_key", "AIzaSyTestKey1234567890abc", True), ("firebase_key", "short", False),
    ("firebase_domain", "my-project.firebaseapp.com", True), ("firebase_domain", "https://x.firebaseapp.com", False),
])
def test_each_sign_in_value_is_checked(kind, value, ok):
    result = bash('signin_value_problem "$KIND" "$VALUE"', KIND=kind, VALUE=value)
    assert (result.returncode == 0) == ok, result.stdout


def test_the_default_is_spaceworks_accounts_only_and_writes_nothing(tmp_path):
    result = questionnaire(tmp_path, GATE + ["1"] + TAIL + question_tail(), write=True)
    assert result.returncode == 0, result.stderr
    assert "sign-in: SpaceWorks accounts only" in result.stdout
    env = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "IDENTITY_PROVIDER" not in env and "SUPABASE_URL" not in env


def test_supabase_records_the_project_url_and_tells_the_operator_the_callback(tmp_path):
    result = questionnaire(tmp_path, GATE + ["2", SUPABASE + "/"] + TAIL + question_tail(), write=True)
    assert result.returncode == 0, result.stderr
    assert "/auth/supabase/callback" in result.stdout and "Platform settings, Single sign-on" in result.stdout
    env = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "IDENTITY_PROVIDER='supabase'" in env and f"SUPABASE_URL='{SUPABASE}'" in env
    assert "FIREBASE_PROJECT_ID" not in env


def test_firebase_records_its_three_public_identifiers_and_reasks_a_bad_one(tmp_path):
    answers = GATE + ["3", "Bad Project", "my-project-42", "AIzaSyTestKey1234567890abc", "my-project-42.firebaseapp.com"]
    result = questionnaire(tmp_path, answers + TAIL + question_tail(), write=True)
    assert result.returncode == 0, result.stderr
    assert "6-30 lowercase letters" in result.stdout
    env = (tmp_path / ".env").read_text(encoding="utf-8")
    for line in ("IDENTITY_PROVIDER='firebase'", "FIREBASE_PROJECT_ID='my-project-42'",
                 "FIREBASE_WEB_API_KEY='AIzaSyTestKey1234567890abc'", "FIREBASE_AUTH_DOMAIN='my-project-42.firebaseapp.com'"):
        assert line in env, line


def test_answers_file_keys_open_the_gate_and_round_trip():
    text = (ROOT / "scripts/setup-question-input.sh").read_text(encoding="utf-8")
    keys = text.split("SETUP_ANSWER_KEYS=(", 1)[1].split(")", 1)[0].split()
    for key in ("SIGNIN_CHOICE", "SUPABASE_URL", "FIREBASE_PROJECT_ID", "FIREBASE_WEB_API_KEY", "FIREBASE_AUTH_DOMAIN"):
        assert key in keys
    services = (ROOT / "scripts/installer/outside-services.sh").read_text(encoding="utf-8")
    assert "DATABASE_CHOICE REDIS_CHOICE EMAIL_CHOICE SIGNIN_CHOICE" in services


def test_setup_seeds_the_provider_through_the_idempotent_command_only_when_chosen(tmp_path):
    calls = tmp_path / "calls"
    script = (f'source scripts/setup-host-orchestration.sh; COMPOSE=(record); record() {{ '
              f'printf "%s|%s|%s\\n" "$*" "${{IDENTITY_PROVIDER:-}}" "${{SUPABASE_URL:-}}" >> "{calls.as_posix()}"; }}; '
              'SIGNIN_CHOICE=1 configure_setup_identity_provider; '
              f'SIGNIN_CHOICE=2 SUPABASE_URL={SUPABASE} configure_setup_identity_provider')
    result = bash(script)
    assert result.returncode == 0, result.stderr
    lines = calls.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert "manage.py add_identity_provider --from-env" in lines[0] and lines[0].endswith(f"|supabase|{SUPABASE}")
    assert "configure_setup_identity_provider" in (ROOT / "setup.sh").read_text(encoding="utf-8")


def test_the_sign_in_helper_ships_with_the_host_bundle_and_the_privileged_inventory():
    from apps.backup.privileged_script_inventory import PRIVILEGED_SCRIPT_NAMES

    assert "installer/outside-signin.sh" in PRIVILEGED_SCRIPT_NAMES
    assert "scripts/installer/outside-signin.sh" in (ROOT / "scripts/install-host-bundle.sh").read_text(encoding="utf-8")


def test_the_installer_sends_nobody_to_the_closed_control_panel_for_mail_or_sign_in():
    """/control/ is closed after an install; both settings are in the staff console (persona-fx-backup F6)."""
    for name in ("setup.sh", "scripts/installer/outside-signin.sh", "scripts/installer/outside-services.sh",
                 "scripts/switch-services.sh"):
        for line in (ROOT / name).read_text(encoding="utf-8").splitlines():
            assert not ("/control/" in line and re.search(r"e-?mail|provider", line, re.I)), f"{name}: {line.strip()}"

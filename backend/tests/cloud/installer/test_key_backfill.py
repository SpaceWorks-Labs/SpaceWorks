"""Legacy key generation requires unused-state proof; configured keys never rotate."""
import base64
from pathlib import Path
import re
import shutil
import subprocess

import pytest
from cryptography.fernet import Fernet

from tests.cloud.installer.clean_environment import KEYS, without_keys

ROOT = Path(__file__).resolve().parents[4]
BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(not BASH, reason="requires Bash")


MASTER, SEARCH = (base64.urlsafe_b64encode(letter * 32).decode() for letter in (b"m", b"s"))


def run(root, proof="1|1", steps="plan_key_backfill\napply_key_backfill\n", **supplied):
    return subprocess.run([BASH, "-c", '''set -euo pipefail
die() { echo "$*" >&2; exit 1; }
compose() { printf '%s\n' "$PROOF"; }
COMPOSE=(compose)
# The app's container, when there is one: CONTAINER holds its settings.
docker() {
  if [[ "$1" == ps ]]; then [[ -z "${CONTAINER:-}" ]] || echo app-id; else printf '%s\n' "${CONTAINER:-}"; fi
}
source "$REPO/scripts/compose-deployment.sh"
source "$REPO/scripts/setup-question-input.sh"
source "$REPO/scripts/setup-write-environment.sh"
source "$REPO/scripts/installer/key-backfill.sh"
''' + steps], env=without_keys(ROOT=root.as_posix(), REPO=ROOT.as_posix(), PROOF=proof, **supplied),
        cwd=root, capture_output=True, text=True, timeout=60)


def backfill(root, supplied):
    return run(root, steps="backfill_absent_continuity_keys\n", **supplied)


def test_unused_keys_are_independent_and_seeded_once(tmp_path):
    (tmp_path / ".env").write_text("SECRET_KEY=existing\n")
    first = run(tmp_path)
    assert first.returncode == 0, first.stderr
    original = (tmp_path / ".env").read_bytes()
    master = re.search(rb"^PII_MASTER_KEY='?([^'\r\n]+)'?\r?$", original, re.M)[1]
    search = re.search(rb"^PII_SEARCH_HASH_KEY='?([^'\r\n]+)'?\r?$", original, re.M)[1]
    assert len(base64.urlsafe_b64decode(master)) == len(base64.urlsafe_b64decode(search)) == 32
    assert master != search and master.decode() not in first.stdout + first.stderr
    second = run(tmp_path, "invalid-unused-proof-not-needed-for-configured-keys")
    assert second.returncode == 0 and (tmp_path / ".env").read_bytes() == original


@pytest.mark.parametrize("proof", ["0|1", "1|0", "0|0", "invalid"])
def test_existing_key_use_or_unknown_proof_cannot_create_replacement_material(tmp_path, proof):
    original = b"SECRET_KEY=existing\nPII_MASTER_KEY=\nPII_SEARCH_HASH_KEY=\n"
    (tmp_path / ".env").write_bytes(original)
    result = run(tmp_path, proof)
    assert result.returncode != 0 and (tmp_path / ".env").read_bytes() == original


@pytest.mark.parametrize("supplied", [
    {"PUSH_TOKEN_HMAC_KEY": "recovered\\key"}, {"PUSH_TOKEN_HMAC_KEY": "recovered-key"},
    {"EMAIL_HOST": "mail.example.org\nINJECTED=1"}])
def test_a_refused_supplied_setting_stops_before_the_first_new_key(tmp_path, supplied):
    original = b"SECRET_KEY=existing\nPUSH_TOKEN_HMAC_KEY=stored-key\n"
    (tmp_path / ".env").write_bytes(original)
    result = run(tmp_path, **supplied)
    assert result.returncode != 0 and (tmp_path / ".env").read_bytes() == original
    assert "stored-key" not in result.stderr and "INJECTED" not in result.stderr


def test_a_retry_takes_the_recovered_keys_a_refused_run_was_given(tmp_path):
    root = tmp_path
    (root / ".env").write_bytes(b"SECRET_KEY='kept'\n")
    push = "recovered-push-key-0123456789-0123456789"
    bad = {"PUSH_TOKEN_HMAC_KEY": push, "EVENT_REGISTRATION_CREDENTIAL_KEYS": "last\\key"}
    assert backfill(root, bad).returncode != 0
    assert (root / ".env").read_bytes() == b"SECRET_KEY='kept'\n"
    result = backfill(root, {"PUSH_TOKEN_HMAC_KEY": push})
    assert result.returncode == 0, result.stderr
    assert f"PUSH_TOKEN_HMAC_KEY='{push}'\n" in (root / ".env").read_text()


def test_a_recovered_key_is_never_silently_dropped_for_another_stored_one(tmp_path):
    root = tmp_path
    original = b"SECRET_KEY='kept'\nPUSH_TOKEN_HMAC_KEY='generated-by-an-earlier-run'\n"
    (root / ".env").write_bytes(original)
    result = backfill(root, {"PUSH_TOKEN_HMAC_KEY": "recovered-push-key"})
    assert result.returncode != 0 and (root / ".env").read_bytes() == original
    assert "already holds another value than the one you gave" in result.stderr
    assert "run the command again without PUSH_TOKEN_HMAC_KEY" in result.stderr
    assert "generated-by" not in result.stderr and "recovered-push-key" not in result.stderr
    same = backfill(root, {"PUSH_TOKEN_HMAC_KEY": "generated-by-an-earlier-run"})
    assert same.returncode == 0, same.stderr


def test_a_given_master_key_is_added_where_none_was_ever_used(tmp_path):
    (tmp_path / ".env").write_bytes(b"SECRET_KEY=existing\n")
    result = run(tmp_path, PII_MASTER_KEY=MASTER)
    assert result.returncode == 0, result.stderr
    assert f"PII_MASTER_KEY={MASTER}\n" in (tmp_path / ".env").read_text()


@pytest.mark.parametrize("name", ["SECRET_KEY", "API_CLIENT_ENC_KEY", "PII_MASTER_KEY", "PII_MASTER_KEY_PREVIOUS"])
def test_an_existing_server_never_ignores_or_takes_another_given_key(tmp_path, name):
    original = f"SECRET_KEY=existing\nPII_MASTER_KEY={SEARCH}\nPII_SEARCH_HASH_KEY={MASTER}\n".encode()
    (tmp_path / ".env").write_bytes(original)
    given = base64.urlsafe_b64encode(b"g" * 32).decode()
    result = run(tmp_path, **{name: given})
    assert result.returncode != 0 and (tmp_path / ".env").read_bytes() == original
    assert f"{name}: " in result.stderr and f"run the command again without {name}" in result.stderr.replace("Run", "run")
    assert given not in result.stdout + result.stderr and SEARCH not in result.stderr


NEW_SERVER = '''keys() {
  check_recovered_keys
  save_key PII_MASTER_KEY fernet_key
  save_key SECRET_KEY rand_key 50
  write_given_older_keys
}
SETTINGS_FILE=.env; : > .env; SETTINGS_LINES=()
keys
'''


def test_a_new_server_takes_the_keys_of_a_lost_one(tmp_path):
    result = run(tmp_path, steps=NEW_SERVER, PII_MASTER_KEY=MASTER, SECRET_KEY="old-secret", PII_MASTER_KEY_PREVIOUS=SEARCH,
                 ACCOUNT_PII_MASTER_KEY_PREVIOUS=SEARCH, TRUSTED_EDGE_INGRESS_SECRET="e" * 40)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / ".env").read_text().splitlines() == [
        f"PII_MASTER_KEY='{MASTER}'", "SECRET_KEY='old-secret'", f"PII_MASTER_KEY_PREVIOUS='{SEARCH}'",
        f"ACCOUNT_PII_MASTER_KEY_PREVIOUS='{SEARCH}'", f"TRUSTED_EDGE_INGRESS_SECRET='{'e' * 40}'"]
    assert MASTER not in result.stdout + result.stderr
    assert result.stdout == ("Keys taken from you: SECRET_KEY, PII_MASTER_KEY, PII_MASTER_KEY_PREVIOUS, ACCOUNT_PII_MASTER_KEY_PREVIOUS, "
                             "TRUSTED_EDGE_INGRESS_SECRET. Every other key is new.\n")
    assert run(tmp_path, steps=NEW_SERVER).stdout == "You gave no keys, so every key of this server is new.\n"


@pytest.mark.parametrize("given", [
    {"PII_MASTER_KEY": "cut-off"}, {"API_CLIENT_ENC_KEY": "'quoted'"}, {"EVENT_STATION_PIN_PEPPER": "short-pepper"},
    {"SECRET_KEY": "back\\slash"}, {"PII_MASTER_KEY": MASTER, "PII_SEARCH_HASH_KEY": MASTER},
    {"PII_MASTER_KEY": MASTER, "PII_SEARCH_HASH_KEY": MASTER.rstrip("=")},
    {"PII_MASTER_KEY": MASTER.rstrip("=")}, {"PII_MASTER_KEY_PREVIOUS": MASTER.rstrip("=")},
    {"ACCOUNT_PII_MASTER_KEY_PREVIOUS": "cut-off"}, {"TRUSTED_EDGE_INGRESS_SECRET": "too-short"},
    {"TRUSTED_EDGE_INGRESS_SECRET": "x" * 257}, {"TRUSTED_EDGE_INGRESS_SECRET": "two words " * 5}])
def test_a_new_server_refuses_a_damaged_key_in_words(tmp_path, given):
    result = run(tmp_path, steps="check_recovered_keys\n", **given)
    assert result.returncode != 0 and "Nothing was changed" in result.stderr
    assert all(name in result.stderr and value not in result.stderr for name, value in given.items())


@pytest.mark.parametrize("saved,given", [
    # The stored search key given as the master key: the app would refuse to start with it.
    (f"PII_SEARCH_HASH_KEY={MASTER}\n", {"PII_MASTER_KEY": MASTER}),
    # The keys of this server are in AWS; Compose would let the given one win until the next start.
    (f"PII_KEY_BROKER=aws_kms\nPII_SEARCH_HASH_KEY={SEARCH}\n", {"PII_MASTER_KEY": MASTER}),
    (f"ACCOUNT_PII_MASTER_KEY_PREVIOUS={SEARCH}\n", {"ACCOUNT_PII_MASTER_KEY_PREVIOUS": MASTER}),
    (f"TRUSTED_EDGE_INGRESS_SECRET={SEARCH}\n", {"TRUSTED_EDGE_INGRESS_SECRET": MASTER}),
    ("EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION=\n",
     {"EVENT_REGISTRATION_CREDENTIAL_KEYS": '{"2":"%s"}' % base64.b64encode(b"2" * 32).decode(), "EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION": "2"})])
def test_a_given_key_that_would_not_be_saved_is_refused(tmp_path, saved, given):
    original = ("SECRET_KEY=existing\n" + saved).encode()
    (tmp_path / ".env").write_bytes(original)
    result = run(tmp_path, steps="plan_key_backfill\napply_key_backfill\nbackfill_absent_continuity_keys\n", **given)
    assert result.returncode != 0 and (tmp_path / ".env").read_bytes() == original
    assert MASTER not in result.stdout + result.stderr


@pytest.mark.parametrize("name", ["SECRET_KEY", "PII_MASTER_KEY", "PUSH_TOKEN_HMAC_KEY", "ACCOUNT_PII_MASTER_KEY_PREVIOUS",
                                  "TRUSTED_EDGE_INGRESS_SECRET"])
@pytest.mark.parametrize("saved", ["", "{name}=\n", "{name}=other\n"])
def test_a_prepared_free_server_refuses_every_key_it_does_not_store(tmp_path, name, saved):
    (tmp_path / ".env").write_text("A=1\n" + saved.format(name=name))
    assert run(tmp_path, steps='check_only_stored_keys "$ROOT/.env"\n').returncode == 0
    refused = run(tmp_path, steps='check_only_stored_keys "$ROOT/.env"\n', **{name: MASTER})
    assert refused.returncode != 0 and f"{name}: " in refused.stderr and MASTER not in refused.stderr
    (tmp_path / ".env").write_text(f"{name}='{MASTER}'\n")
    assert run(tmp_path, steps='check_only_stored_keys "$ROOT/.env"\n', **{name: MASTER}).returncode == 0


def test_the_helpers_may_be_loaded_twice_and_in_any_order(tmp_path):
    (tmp_path / ".env").write_text("SECRET_KEY=existing\n")
    order = '''for part in environment-continuity env-file key-backfill environment-continuity; do
  source "$REPO/scripts/installer/$part.sh"
done
source "$REPO/scripts/setup-write-environment.sh"
plan_key_backfill; plan_key_backfill
apply_key_backfill; backfill_absent_continuity_keys
cp .env once
plan_key_backfill; apply_key_backfill; backfill_absent_continuity_keys
cmp .env once
'''
    result = run(tmp_path, steps=order, PII_MASTER_KEY=MASTER, PUSH_TOKEN_HMAC_KEY="p" * 64)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / ".env").read_text().count(MASTER) == 1


OLD, NEW = (base64.b64encode(letter * 32).decode() for letter in (b"1", b"2"))
RING, VERSION = "EVENT_REGISTRATION_CREDENTIAL_KEYS", "EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION"


@pytest.mark.parametrize("step", ["write_continuity_keys .env\n", "backfill_absent_continuity_keys\n"])
def test_the_version_of_a_given_key_ring_is_kept(tmp_path, step):
    (tmp_path / ".env").write_bytes(b"SECRET_KEY=existing\n")
    result = run(tmp_path, steps=step, **{RING: f'{{"1":"{OLD}", "2":"{NEW}"}}', VERSION: "2"})
    assert result.returncode == 0, result.stderr
    text = (tmp_path / ".env").read_text()
    assert f"{VERSION}='2'\n" in text and text.count(VERSION) == 1


@pytest.mark.parametrize("given", [{VERSION: "2"}, {RING: f'{{"2":"{NEW}"}}'}, {RING: f'{{"1":"{OLD}"}}', VERSION: "2"}])
def test_a_key_ring_without_its_version_is_refused(tmp_path, given):
    (tmp_path / ".env").write_bytes(b"SECRET_KEY=existing\n")
    result = run(tmp_path, **given)
    assert result.returncode != 0 and VERSION in result.stderr and OLD not in result.stderr and NEW not in result.stderr
    assert (tmp_path / ".env").read_bytes() == b"SECRET_KEY=existing\n"


@pytest.mark.parametrize("step", ["write_continuity_keys .env\n", "plan_key_backfill\n", "backfill_absent_continuity_keys\n"])
@pytest.mark.parametrize("name,value", [
    ("ACCOUNT_PII_MASTER_KEY", MASTER[:-9]), ("ACCOUNT_PII_MASTER_KEY", MASTER.rstrip("=")),
    ("EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY", OLD[:-9]), (RING, OLD), (RING, f'{{"1":"{OLD[:-9]}"}}'),
    (RING, f'{{"1":"{OLD}","2":"cut-off"}}'), (RING, f'{{"1":"{OLD}"'), (RING, f"{{1:{OLD}}}")])
def test_a_damaged_key_is_refused_before_anything_is_saved(tmp_path, step, name, value):
    (tmp_path / ".env").write_bytes(b"SECRET_KEY=existing\n")
    result = run(tmp_path, steps=step, **{name: value})
    assert result.returncode != 0 and f"{name} is not a complete key" in result.stderr
    assert value not in result.stderr and (tmp_path / ".env").read_bytes() == b"SECRET_KEY=existing\n"


def app_reads(name, value):
    """The way the app reads this key (brokers/local.py, audit/keys.py, apiclients/crypto.py, blind_index.py)."""
    if name == "PII_SEARCH_HASH_KEY":
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    Fernet(value)
    return base64.urlsafe_b64decode(value)


# The same 32 bytes in the two base64 alphabets: `openssl rand -base64 32` writes the first one.
PLAIN = base64.b64encode(b"\xfb\xff\xbf" * 10 + b"\xfb\xff").decode()
URL_SAFE = PLAIN.replace("+", "-").replace("/", "_")
EITHER = ["API_CLIENT_ENC_KEY", "AUDIT_MAC_MASTER_KEY", "PII_MASTER_KEY", "PII_MASTER_KEY_PREVIOUS", "PII_SEARCH_HASH_KEY",
          "ACCOUNT_PII_MASTER_KEY", "ACCOUNT_PII_MASTER_KEY_PREVIOUS"]
ALL_KEYS_OF_A_NEW_SERVER = '''keys() {
  check_recovered_keys
  for made in API_CLIENT_ENC_KEY AUDIT_MAC_MASTER_KEY PII_MASTER_KEY PII_SEARCH_HASH_KEY; do
    save_key "$made" fernet_key
  done
  write_given_older_keys
  write_continuity_keys .env
}
SETTINGS_FILE=.env; : > .env
keys
'''


@pytest.mark.parametrize("name", EITHER)
def test_a_new_server_saves_a_key_in_either_base64_alphabet_as_it_was_given(tmp_path, name):
    assert "+" in PLAIN and "/" in PLAIN and app_reads(name, PLAIN) == app_reads(name, URL_SAFE)
    result = run(tmp_path, steps=ALL_KEYS_OF_A_NEW_SERVER, **{name: PLAIN})
    assert result.returncode == 0, result.stderr
    assert f"{name}='{PLAIN}'\n" in (tmp_path / ".env").read_text()


@pytest.mark.parametrize("name", EITHER)
def test_a_stored_key_given_in_the_other_alphabet_is_the_same_key(tmp_path, name):
    original = f"SECRET_KEY=existing\n{name}='{URL_SAFE}'\n".encode()
    (tmp_path / ".env").write_bytes(original)
    for step in ('check_recovered_keys "$ROOT/.env"; check_supplied_continuity_keys "$ROOT/.env"\n', 'check_only_stored_keys "$ROOT/.env"\n'):
        same = run(tmp_path, steps=step, **{name: PLAIN})
        assert same.returncode == 0, same.stderr
        other = run(tmp_path, steps=step, **{name: MASTER})
        assert other.returncode != 0 and f"{name}: " in other.stderr and "already holds another value" in other.stderr
    assert (tmp_path / ".env").read_bytes() == original


def test_one_key_in_two_alphabets_is_not_two_keys(tmp_path):
    result = run(tmp_path, steps="check_recovered_keys\n", PII_MASTER_KEY=PLAIN, PII_SEARCH_HASH_KEY=URL_SAFE.rstrip("="))
    assert result.returncode != 0 and "must be two different keys" in result.stderr


@pytest.mark.parametrize("name,value", [("EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY", URL_SAFE), (RING, f'{{"1":"{URL_SAFE}"}}')])
def test_the_event_keys_keep_the_one_alphabet_the_app_reads(tmp_path, name, value):
    with pytest.raises(ValueError):
        base64.b64decode(URL_SAFE, validate=True)  # apps/events/credentials/crypto.py
    (tmp_path / ".env").write_bytes(b"SECRET_KEY=existing\n")
    result = run(tmp_path, **{name: value})
    assert result.returncode != 0 and f"{name} is not a complete key" in result.stderr


@pytest.mark.parametrize("step", ["write_continuity_keys .env\n", "plan_key_backfill\n", "backfill_absent_continuity_keys\n"])
def test_a_push_key_the_app_cannot_use_is_refused(tmp_path, step):
    (tmp_path / ".env").write_bytes(b"SECRET_KEY=existing\n")
    result = run(tmp_path, steps=step, PUSH_TOKEN_HMAC_KEY="s" * 31)  # integrations/views_push.py needs 32
    assert result.returncode != 0 and "PUSH_TOKEN_HMAC_KEY is not a complete key" in result.stderr
    assert (tmp_path / ".env").read_bytes() == b"SECRET_KEY=existing\n"
    assert run(tmp_path, steps=step, PUSH_TOKEN_HMAC_KEY="s" * 32).returncode == 0


@pytest.mark.parametrize("name", ["PII_MASTER_KEY", "PII_SEARCH_HASH_KEY", "AUDIT_MAC_MASTER_KEY", "PUSH_TOKEN_HMAC_KEY", "SECRET_KEY"])
def test_the_account_key_must_be_a_key_of_its_own(tmp_path, name):
    settings = tmp_path / ".env"
    other = URL_SAFE.rstrip("=") if name == "PII_SEARCH_HASH_KEY" else URL_SAFE
    original = f"{'' if name == 'SECRET_KEY' else 'SECRET_KEY=existing'}\n{name}={other}\n".encode()
    settings.write_bytes(original)
    for step in ("write_continuity_keys .env\n", "backfill_absent_continuity_keys\n"):
        result = run(tmp_path, steps=step, ACCOUNT_PII_MASTER_KEY=PLAIN)
        assert result.returncode != 0 and f"ACCOUNT_PII_MASTER_KEY and {name} must be two different keys" in result.stderr
        assert settings.read_bytes() == original and PLAIN not in result.stderr
    # Both stored already: an update never stops on it, also when the same keys are given again.
    settings.write_bytes(original + f"ACCOUNT_PII_MASTER_KEY={URL_SAFE}\n".encode())
    stored = run(tmp_path, steps='check_supplied_continuity_keys "$ROOT/.env"\n', ACCOUNT_PII_MASTER_KEY=PLAIN)
    assert stored.returncode == 0, stored.stderr


# A hand-made key, as Django's own generator makes them. Compose replaces "$def", so the app runs with another value.
DOLLAR = pytest.mark.parametrize("secret", ["abc$def-hand-made-key", '"abc$def-hand-made-key"'], ids=["bare", "double-quoted"])


@DOLLAR
def test_a_server_whose_secret_key_only_compose_can_read_goes_on_when_nothing_is_given(tmp_path, secret):
    """Setup again and an update (both plan, then add what is missing), and the check of a restore (review F6)."""
    settings = tmp_path / ".env"
    settings.write_bytes(f"SECRET_KEY={secret}\n".encode())
    every = "plan_key_backfill\napply_key_backfill\nbackfill_absent_continuity_keys\n"
    first = run(tmp_path, steps=every)
    assert first.returncode == 0, first.stderr
    saved = settings.read_bytes()
    assert saved.startswith(f"SECRET_KEY={secret}\n".encode()) and b"\nACCOUNT_PII_MASTER_KEY=" in saved
    again = run(tmp_path, steps=every + 'check_only_stored_keys "$ROOT/.env"\n')
    assert again.returncode == 0, again.stderr
    assert settings.read_bytes() == saved


def test_no_check_reads_a_stored_key_when_nothing_is_given(tmp_path):
    """Setup and update (check_given_keys), rollback, restore and the settings scripts (check_only_stored_keys)."""
    original = "".join(f"{name}=abc$def\n" for name in KEYS).encode()
    (tmp_path / ".env").write_bytes(original)
    result = run(tmp_path, steps='check_given_keys\nRELEASE_ROLLBACK=1 check_given_keys\ncheck_only_stored_keys "$ROOT/.env"\n'
                                 'check_recovered_keys "$ROOT/.env"\ncheck_supplied_continuity_keys "$ROOT/.env"\n')
    assert (result.returncode, result.stderr) == (0, "")
    assert (tmp_path / ".env").read_bytes() == original


@DOLLAR
def test_the_advice_for_such_a_key_never_changes_the_key_in_use(tmp_path, secret):
    original = f"SECRET_KEY={secret}\nACCOUNT_PII_MASTER_KEY={URL_SAFE}\n".encode()
    (tmp_path / ".env").write_bytes(original)
    result = run(tmp_path, SECRET_KEY="given-secret")
    assert result.returncode != 0 and (tmp_path / ".env").read_bytes() == original
    assert "Write the value that the app uses now" in result.stderr and "again without SECRET_KEY" in result.stderr
    assert "hand-made" not in result.stderr and "given-secret" not in result.stderr
    # Another key that is given is compared without reading this one.
    other = run(tmp_path, steps='check_supplied_continuity_keys "$ROOT/.env"\n', ACCOUNT_PII_MASTER_KEY=URL_SAFE)
    assert other.returncode == 0, other.stderr


@pytest.mark.parametrize("name,value", [("PUSH_TOKEN_HMAC_KEY", "p" * 64), ("ACCOUNT_PII_MASTER_KEY", MASTER),
                                        ("ACCOUNT_PII_MASTER_KEY_PREVIOUS", MASTER), (VERSION, "1")])
def test_a_key_that_is_declared_but_empty_is_not_called_another_value(tmp_path, name, value):
    original = f"SECRET_KEY=existing\n{name}=\n".encode()
    (tmp_path / ".env").write_bytes(original)
    given = {name: value, **({RING: f'{{"1":"{OLD}"}}'} if name == VERSION else {})}
    result = run(tmp_path, **given)
    assert result.returncode != 0 and (tmp_path / ".env").read_bytes() == original
    assert f"{name}: " in result.stderr and "does not hold this key" in result.stderr
    assert "another value" not in result.stderr and value not in result.stderr.replace(f"{name}: ", "").split()


# The random source or a program of the generator fails: on a full or broken server, or one short of processes.
BROKEN = {"nothing": "rand_key() { return 1; }; fernet_key() { return 1; }; head() { return 1; }\n",
          "cut-off": "tr() { command tr \"$@\" | command head -c 9; }; base64() { command base64 | command head -c 9; }\n"}


@pytest.mark.parametrize("how", BROKEN)
@pytest.mark.parametrize("name", ["SECRET_KEY", "EVENT_STATION_PIN_PEPPER", "PII_MASTER_KEY", "PUSH_TOKEN_HMAC_KEY", RING])
def test_a_key_that_could_not_be_made_is_never_saved(tmp_path, how, name):
    (tmp_path / ".env").write_bytes(b"A=1\n")
    maker = {"SECRET_KEY": "rand_key 50", "EVENT_STATION_PIN_PEPPER": "rand_key 50", "PII_MASTER_KEY": "fernet_key"}.get(
        name, f"continuity_key_value {name}")
    result = run(tmp_path, steps=BROKEN[how] + f"save_key {name} {maker}\n")
    assert result.returncode != 0 and f"{name} could not be made on this server" in result.stderr
    assert (tmp_path / ".env").read_bytes() == b"A=1\n"


@pytest.mark.parametrize("how", BROKEN)
@pytest.mark.parametrize("step", ["plan_key_backfill\napply_key_backfill\n", "backfill_absent_continuity_keys\n",
                                  'source "$REPO/scripts/installer/setup-state.sh"\nSPACEWORKS_OPERATION_LOCK_HELD=1 ensure_station_pepper\n'])
def test_an_update_adds_no_empty_key_when_none_could_be_made(tmp_path, how, step):
    (tmp_path / ".env").write_bytes(b"SECRET_KEY=existing\n")
    result = run(tmp_path, steps=BROKEN[how] + step)
    assert result.returncode != 0 and (tmp_path / ".env").read_bytes() == b"SECRET_KEY=existing\n"
    assert "could not" in result.stderr.lower()


def test_a_stored_key_in_another_form_does_not_stop_the_same_given_one(tmp_path):
    (tmp_path / ".env").write_text("ACCOUNT_PII_MASTER_KEY=older-form\n")
    result = run(tmp_path, ACCOUNT_PII_MASTER_KEY="older-form")
    assert result.returncode == 0, result.stderr


def test_both_setup_profiles_use_a_given_key_for_every_key_they_make():
    script = (ROOT / "scripts/setup-write-environment.sh").read_text(encoding="utf-8")
    assert script.count("  check_recovered_keys\n") == script.count("  write_given_older_keys\n") == 2
    names = re.search(r"^RECOVERED_KEY_NAMES=\(([A-Z0-9_\s]+)\)$", (
        ROOT / "scripts/installer/environment-continuity.sh").read_text(encoding="utf-8"), re.M)[1].split()
    made = re.findall(r"^  save_key ([A-Z_]+) (?:rand_key 50|fernet_key)$", script, re.M)
    assert set(made) == set(names[:6]) and script.count("$(given_or_new ") == 4
    assert not re.search(r'(?:env_setting|env_file_update)[^\n|&]*\$\((?:rand_key|fernet_key|given_or_new)', script)
    continuity = re.search(r"^CONTINUITY_KEY_NAMES=\(([A-Z0-9_\s]+)\)$", script, re.M)[1].split()
    # These two are ordinary settings of environment-continuity.sh, also written with the older keys.
    assert {*names, *continuity, "ACCOUNT_PII_MASTER_KEY_PREVIOUS", "TRUSTED_EDGE_INGRESS_SECRET", VERSION} == set(KEYS)


def test_a_settings_file_that_is_a_link_or_of_the_free_profile_is_refused_with_the_reason(tmp_path):
    (tmp_path / "elsewhere").write_bytes(b"SECRET_KEY=existing\n")
    (tmp_path / ".env").symlink_to(tmp_path / "elsewhere")
    result = run(tmp_path, steps="plan_installer_environment\n")
    assert result.returncode != 0 and "must be a regular file, not a link" in result.stderr
    (tmp_path / ".env").unlink()
    (tmp_path / ".env").write_bytes(b"SPACEWORKS_DEPLOYMENT_PROFILE=free\n")
    result = run(tmp_path, steps="plan_installer_environment\n")
    assert result.returncode != 0 and "free profile" in result.stderr


def test_the_settings_that_choose_a_backup_or_kms_key_reach_no_started_program(tmp_path):
    """The wrapper of an older release, which an update still uses at first, passes them on (review F7)."""
    names = {"BACKUP_AGE_RECIPIENT": "age1other", "TENANT_MIGRATION_AGE_RECIPIENT": "age1other", "PII_KEY_BROKER": "aws_kms",
             "BACKUP_ARCHIVE_SIGNING_PRIVATE_KEY": "other", "BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY": "other",
             "PII_AWS_KMS_KEY_ID": "other", "ACCOUNT_PII_AWS_KMS_KEY_ID": "other", "ACCOUNT_PII_KEY_BROKER": "local",
             "PII_AWS_KMS_REGION": "other", "PII_AWS_KMS_ENDPOINT_URL": "other"}
    (tmp_path / ".env").write_text("".join(f"{name}={value}\n" for name, value in names.items()))
    seen = f"env | grep -E '^({'|'.join(names)})=' || true\n"
    result = run(tmp_path, steps="check_given_keys\n" + seen + 'echo "kept $ACCOUNT_PII_KEY_BROKER"\n', **names)
    assert (result.returncode, result.stdout) == (0, "kept local\n"), result.stderr


def test_aws_broker_does_not_generate_an_unused_local_master(tmp_path):
    (tmp_path / ".env").write_text("PII_KEY_BROKER=aws_kms\n")
    result = run(tmp_path)
    assert result.returncode == 0, result.stderr
    data = (tmp_path / ".env").read_text()
    assert "PII_MASTER_KEY=" not in data and "PII_SEARCH_HASH_KEY=" in data


def test_invalid_existing_key_refuses_before_changes_without_echoing_value(tmp_path):
    original = b"PII_MASTER_KEY=invalid-key-do-not-echo\n"
    (tmp_path / ".env").write_bytes(original)
    result = run(tmp_path)
    assert result.returncode != 0 and (tmp_path / ".env").read_bytes() == original
    assert "invalid-key-do-not-echo" not in result.stdout + result.stderr

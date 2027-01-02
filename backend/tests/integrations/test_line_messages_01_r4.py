"""line-messages-01-r4: STOP opt-outs survive a backup restore, the upgrade to an independent hash
key, and the lifting of an unresolved-receipt hold.

F1: archives carry MESSAGING_RECIPIENT_HASH_KEY and SECRET_KEY_FALLBACKS (continuity schema 3);
version-2 archives are still accepted and leave the target's own values in place.
F2: the deploy-check hint never tells an operator to copy SECRET_KEY.
F3: a hold created under SECRET_KEY is lifted once the hash key is set.
"""
import base64
import importlib.util
import json
from pathlib import Path
import re
from types import SimpleNamespace

import pytest
from django.db import transaction

from apps.backup import archive_payload
from apps.backup.continuity import validate_continuity_secrets
from apps.backup.import_preflight import ImportPreflightError, _validate_continuity_secrets
from apps.integrations.messaging.checks import check_recipient_hash_key
from apps.integrations.messaging.protections import recipient_hash, suppressed
from apps.integrations.messaging.stops import process_stop
from cloud_contracts import continuity as contract

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("merge_continuity_r4", ROOT / "scripts/installer/merge-continuity.py")
MERGE = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(MERGE)

K1 = "source-hash-key-" + "a" * 48
K2 = "target-hash-key-" + "b" * 48
PHONE = "+14155550123"
NEW = ("MESSAGING_RECIPIENT_HASH_KEY", "SECRET_KEY_FALLBACKS")
OLD_KEYS = "MESSAGING_RECIPIENT_HASH_KEY_PREVIOUS"  # version 4 (persona-fx-backup-r2 F1)
KEY_IN_USE, EVENT_KEYS = "EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION", "EVENT_REGISTRATION_CREDENTIAL_KEYS"  # version 5
TWO_KEYS = json.dumps({number: base64.b64encode(number.encode() * 32).decode() for number in ("1", "2")})


def _payload(names, **overrides):
    # Every value a usable 32-byte urlsafe key, as the archive fixtures use.
    values = {name: base64.urlsafe_b64encode(bytes([index + 1]) * 32).decode()
              for index, name in enumerate(contract.CONTINUITY_KEYS)}
    values.update({"SECRET_KEY": "source-django-key", "SECRET_KEY_FALLBACKS": "", OLD_KEYS: "", KEY_IN_USE: "1"})
    values.update(overrides)
    return {name: values[name] for name in names}


def _v5(**overrides):
    return _payload(contract.CONTINUITY_KEYS, **overrides)


def _v4(**overrides):
    return _payload(contract.CONTINUITY_KEYS_V4, **overrides)


def _v3(**overrides):
    return _payload(contract.CONTINUITY_KEYS_V3, **overrides)


def _v2(**overrides):
    return _payload(contract.CONTINUITY_KEYS_V2, **overrides)


TARGET = f"DEBUG=0\nSECRET_KEY='target-django-key'\nMESSAGING_RECIPIENT_HASH_KEY='{K2}'\nSECRET_KEY_FALLBACKS=\n"


def _restored(payload):
    """The .env merge-continuity.py writes on the target, read back as Compose reads it."""
    text = MERGE.merge(TARGET, MERGE.validated(dict(payload)))
    values = {}
    for line in text.splitlines():
        match = re.fullmatch(r"([A-Z_][A-Z0-9_]*)=(?:'((?:[^'\\]|\\')*)'|(.*))", line)
        values[match.group(1)] = (match.group(2) or "").replace("\\'", "'") if match.group(2) is not None \
            else match.group(3)
    return text, values


# F1: the contract and its mirror.

def test_schema_three_adds_the_hash_key_and_fallbacks_and_the_mirror_matches():
    assert contract.CONTINUITY_SCHEMA_VERSION == 5
    assert set(NEW) <= set(contract.CONTINUITY_KEYS)
    assert set(contract.CONTINUITY_KEYS_V4) == set(contract.CONTINUITY_KEYS) - {KEY_IN_USE}
    assert set(contract.CONTINUITY_KEYS_V3) == set(contract.CONTINUITY_KEYS_V4) - {OLD_KEYS}
    assert MERGE.CONTINUITY_KEYS_V4 == contract.CONTINUITY_KEYS_V4
    assert set(contract.CONTINUITY_KEYS_V2) == set(contract.CONTINUITY_KEYS_V3) - set(NEW)
    assert MERGE.CONTINUITY_KEYS_V3 == contract.CONTINUITY_KEYS_V3
    assert MERGE.CONTINUITY_KEYS == contract.CONTINUITY_KEYS
    assert MERGE.CONTINUITY_KEYS_V2 == contract.CONTINUITY_KEYS_V2
    escrow = json.loads((ROOT / "deploy/contracts/continuity.json").read_text(encoding="utf-8"))["keys"]
    assert {*NEW, OLD_KEYS, KEY_IN_USE} <= set(escrow)


def test_version_four_carries_the_old_opt_out_keys_and_an_older_archive_keeps_the_targets():
    text = MERGE.merge(TARGET + f"{OLD_KEYS}='mine'\n", MERGE.validated(_v4(**{OLD_KEYS: "leaked,older"})))
    assert f"{OLD_KEYS}='leaked,older'\n" in text and "SECRET_KEY_FALLBACKS=''\n" in text
    assert f"{OLD_KEYS}='mine'\n" in MERGE.merge(TARGET + f"{OLD_KEYS}='mine'\n", MERGE.validated(_v3()))
    with pytest.raises(ValueError):
        validate_continuity_secrets(_v4(**{OLD_KEYS: "old\\key"}))


@pytest.mark.parametrize("payload,expected", [
    (_v5(**{EVENT_KEYS: TWO_KEYS, KEY_IN_USE: "2"}), "2"),
    (_v5(**{EVENT_KEYS: TWO_KEYS, KEY_IN_USE: "1"}), "1"),  # key 2 is prepared, key 1 is still in use
    # An older archive does not say it: the highest number of its keys, never the number of the new server.
    (_v4(**{EVENT_KEYS: TWO_KEYS}), "2"), (_v2(**{EVENT_KEYS: TWO_KEYS}), "2"),
    (_v4(**{EVENT_KEYS: json.dumps({"9": "a", "10": "b"})}), "10"),
    (_v4(**{EVENT_KEYS: ""}), "7"), (_v5(**{EVENT_KEYS: "", KEY_IN_USE: ""}), "7"),
])
def test_a_restore_uses_the_event_key_that_the_source_used(payload, expected):
    text = MERGE.merge(TARGET + f"{KEY_IN_USE}='7'\n", MERGE.validated(dict(payload)))
    assert re.findall(rf"^{KEY_IN_USE}=(.*)$", text, re.M) == [f"'{expected}'"]


def test_a_malformed_number_of_the_event_key_is_refused():
    with pytest.raises(ValueError):
        validate_continuity_secrets(_v5(**{KEY_IN_USE: "two"}))


def test_the_archive_carries_the_number_of_the_event_key_in_use(tmp_path, monkeypatch, settings):
    for name in contract.CONTINUITY_KEYS:
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("SECRET_KEY", "source-django-key")
    monkeypatch.setenv(EVENT_KEYS, TWO_KEYS)
    monkeypatch.setenv(KEY_IN_USE, "2")
    settings.EVENT_STATION_PIN_PEPPER = "p" * 40
    archive_payload._write_continuity_keys(tmp_path / "keys" / "env.json")
    written = json.loads((tmp_path / "keys" / "env.json").read_text(encoding="utf-8"))
    assert (written[EVENT_KEYS], written[KEY_IN_USE]) == (TWO_KEYS, "2")
    assert MERGE.validated(written)


def test_archive_writer_carries_the_hash_key_and_the_fallbacks(tmp_path, monkeypatch, settings):
    for name in contract.CONTINUITY_KEYS:
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("SECRET_KEY", "source-django-key")
    monkeypatch.setenv("MESSAGING_RECIPIENT_HASH_KEY", K1)
    monkeypatch.setenv("SECRET_KEY_FALLBACKS", "older-django-key-2,older-django-key-1")
    settings.EVENT_STATION_PIN_PEPPER = "p" * 40
    archive_payload._write_continuity_keys(tmp_path / "keys" / "env.json")
    written = json.loads((tmp_path / "keys" / "env.json").read_text(encoding="utf-8"))
    assert set(written) == set(contract.CONTINUITY_KEYS)
    assert written["MESSAGING_RECIPIENT_HASH_KEY"] == K1
    assert written["SECRET_KEY_FALLBACKS"] == "older-django-key-2,older-django-key-1"


def test_merge_restores_the_source_hash_key_over_the_targets_own():
    text, values = _restored(_v3(MESSAGING_RECIPIENT_HASH_KEY=K1, SECRET_KEY_FALLBACKS="old-b,old-a"))
    assert values["MESSAGING_RECIPIENT_HASH_KEY"] == K1
    assert values["SECRET_KEY_FALLBACKS"] == "old-b,old-a"
    assert values["SECRET_KEY"] == "source-django-key"
    assert text.count("MESSAGING_RECIPIENT_HASH_KEY=") == 1 and text.count("SECRET_KEY_FALLBACKS=") == 1


def test_a_version_two_archive_is_accepted_and_keeps_the_targets_key():
    text, values = _restored(_v2())
    assert values["MESSAGING_RECIPIENT_HASH_KEY"] == K2
    assert values["SECRET_KEY_FALLBACKS"] == ""
    assert values["SECRET_KEY"] == "source-django-key"


def test_an_unset_source_hash_key_keeps_the_targets_key():
    # The source hashed under SECRET_KEY, which is restored and still looked up; the target keeps
    # its own key so its deploy check (integrations.E001) still passes.
    _, values = _restored(_v3(MESSAGING_RECIPIENT_HASH_KEY=""))
    assert values["MESSAGING_RECIPIENT_HASH_KEY"] == K2


@pytest.mark.parametrize("payload", [
    {name: "v" for name in contract.CONTINUITY_KEYS if name != "SECRET_KEY_FALLBACKS"},
    {name: "v" for name in contract.CONTINUITY_KEYS if name != "MESSAGING_RECIPIENT_HASH_KEY"},
    {**{name: "v" for name in contract.CONTINUITY_KEYS}, "DEBUG": "1"},
])
def test_any_other_name_set_is_refused_everywhere(payload):
    with pytest.raises(ValueError):
        MERGE.validated(payload)
    with pytest.raises(ValueError):
        validate_continuity_secrets(payload)
    with pytest.raises(ImportPreflightError) as raised:
        _validate_continuity_secrets(payload)
    assert raised.value.reason == "continuity_secret_names"


def test_merge_still_refuses_a_backslash_in_the_new_names():
    for name in NEW:
        with pytest.raises(ValueError):
            MERGE.validated(_v3(**{name: "a\\b" + "c" * 40}))


def test_import_preflight_accepts_both_versions():
    _validate_continuity_secrets(_v3(MESSAGING_RECIPIENT_HASH_KEY=K1, SECRET_KEY_FALLBACKS="a,b"))
    _validate_continuity_secrets(_v3(MESSAGING_RECIPIENT_HASH_KEY=""))
    _validate_continuity_secrets(_v2())


@pytest.mark.parametrize("overrides", [
    {"MESSAGING_RECIPIENT_HASH_KEY": "short"},
    {"MESSAGING_RECIPIENT_HASH_KEY": "é" * 40},
    {"MESSAGING_RECIPIENT_HASH_KEY": "k" * 40 + "\\"},
    {"SECRET_KEY_FALLBACKS": "old\\key"},
])
def test_a_malformed_new_value_is_refused(overrides):
    with pytest.raises(ValueError):
        validate_continuity_secrets(_v3(**overrides))
    with pytest.raises(ImportPreflightError) as raised:
        _validate_continuity_secrets(_v3(**overrides))
    assert raised.value.reason == "continuity_secret_value"


# F2: the deploy-check hint.

def test_the_deploy_check_hint_never_says_to_copy_secret_key(settings):
    settings.DEBUG, settings.MESSAGING_RECIPIENT_HASH_KEY = False, ""
    (issue,) = check_recipient_hash_key()
    assert issue.id == "integrations.E001"
    assert issue.msg == "MESSAGING_RECIPIENT_HASH_KEY is not set and DEBUG is False."
    assert "current SECRET_KEY" not in issue.hint
    assert "new random value" in issue.hint and OLD_KEYS in issue.hint and "FALLBACKS" not in issue.hint


# PostgreSQL: the STOP ledger through the database.

def _stop(sender, phone):
    process_stop(SimpleNamespace(channel="sms", sender_key=sender,
                                 payload={"stop": True, "phone_hash": recipient_hash("phone", phone)}))


@pytest.mark.django_db
def test_a_stop_survives_a_restore_onto_a_host_with_its_own_key(settings):
    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = "source-django-key", []
    settings.MESSAGING_RECIPIENT_HASH_KEY = K1
    _stop("restore-sender", PHONE)

    # The target generated K2; the restore merges the archive's continuity over it.
    _, values = _restored(_v3(MESSAGING_RECIPIENT_HASH_KEY=K1))
    settings.SECRET_KEY = values["SECRET_KEY"]
    settings.SECRET_KEY_FALLBACKS = [key for key in values["SECRET_KEY_FALLBACKS"].split(",") if key]
    settings.MESSAGING_RECIPIENT_HASH_KEY = values["MESSAGING_RECIPIENT_HASH_KEY"]
    assert suppressed("sms", "restore-sender", recipient_hash("phone", PHONE))

    # Before schema 3 the target kept K2 and the opt-out stopped matching.
    settings.MESSAGING_RECIPIENT_HASH_KEY = K2
    assert not suppressed("sms", "restore-sender", recipient_hash("phone", PHONE))


@pytest.mark.django_db
def test_a_version_two_restore_still_honours_stops_stored_under_secret_key(settings):
    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = "source-django-key", []
    settings.MESSAGING_RECIPIENT_HASH_KEY = ""
    _stop("v2-sender", PHONE)

    _, values = _restored(_v2())
    settings.SECRET_KEY = values["SECRET_KEY"]
    settings.MESSAGING_RECIPIENT_HASH_KEY = values["MESSAGING_RECIPIENT_HASH_KEY"]
    assert settings.MESSAGING_RECIPIENT_HASH_KEY == K2
    assert suppressed("sms", "v2-sender", recipient_hash("phone", PHONE))


@pytest.mark.django_db
def test_upgrade_to_an_independent_key_keeps_old_stops_and_hashes_new_ones_under_it(settings):
    from apps.integrations.models import MessagingSuppression

    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = "django-key", []
    settings.MESSAGING_RECIPIENT_HASH_KEY = ""
    _stop("upgrade-sender", PHONE)

    settings.MESSAGING_RECIPIENT_HASH_KEY = "independent-" + "k" * 40
    assert suppressed("sms", "upgrade-sender", recipient_hash("phone", PHONE))
    other = "+14155550199"
    _stop("upgrade-sender", other)
    assert MessagingSuppression.objects.filter(sender_key="upgrade-sender",
        recipient_hash=str(recipient_hash("phone", other))).exists()


# F3: the unresolved-receipt hold.

@pytest.mark.django_db
def test_a_hold_created_before_the_key_was_set_is_lifted_once_resolved(settings):
    from apps.integrations.models import MessagingSuppression
    from apps.integrations.models_cutover import NotificationIngress
    from apps.integrations.notification_ingress import _protect_locked

    settings.SECRET_KEY, settings.SECRET_KEY_FALLBACKS = "django-key", []
    settings.MESSAGING_RECIPIENT_HASH_KEY = ""
    receipt = NotificationIngress(transport="legacy", channel="sms", provider="twilio",
                                  sender_key="held-sender", dedupe_key="r4-f3-hold")
    receipt.set_payload({"stop": True, "correlation_missing": True})
    receipt.save()
    with transaction.atomic():
        _protect_locked(receipt)
    hold = MessagingSuppression.objects.get(sender_key="held-sender", recipient_kind="sender")
    assert suppressed("sms", "held-sender", recipient_hash("phone", "+14155550100"))

    settings.MESSAGING_RECIPIENT_HASH_KEY = "independent-" + "k" * 40
    receipt.set_payload({"stop": True, "phone_hash": recipient_hash("phone", PHONE)})
    receipt.save(update_fields=["payload"])
    with transaction.atomic():
        _protect_locked(receipt)
    hold.refresh_from_db()
    receipt.refresh_from_db()
    assert hold.lifted_at is not None and receipt.protection_applied
    assert not suppressed("sms", "held-sender", recipient_hash("phone", "+14155550100"))
    assert suppressed("sms", "held-sender", recipient_hash("phone", PHONE))

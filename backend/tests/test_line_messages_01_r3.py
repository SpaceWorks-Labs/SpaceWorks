"""line-messages-01-r3 F1: the cloud wizard and the escrow contract carry MESSAGING_RECIPIENT_HASH_KEY.

Without it a cloud deploy fails `check --deploy` (integrations.E001), and a host rebuilt from escrow gets a
different key, so every stored STOP suppression stops matching and opted-out numbers become messageable again.
"""
import importlib.util
import json
from pathlib import Path
import re
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from cloud_setup import secrets as cloud_secrets  # noqa: E402
from cloud_setup.errors import SetupError  # noqa: E402

NAME = "MESSAGING_RECIPIENT_HASH_KEY"
needs_crypto = pytest.mark.skipif(importlib.util.find_spec("cryptography") is None,
                                  reason="Backend cryptography dependency unavailable locally")


@pytest.fixture
def plain_files(monkeypatch):
    """Plain JSON files instead of the POSIX-only private-file checks; no age-keygen."""
    monkeypatch.setattr(cloud_secrets, "write_json", lambda path, value: Path(path).write_text(json.dumps(value)))
    monkeypatch.setattr(cloud_secrets, "read_json", lambda path: json.loads(Path(path).read_text()))
    monkeypatch.setattr(cloud_secrets, "age_identity", lambda directory, values: None)
    monkeypatch.setattr(cloud_secrets, "restore_key", lambda directory, values: None)


def _ensure(root):
    return cloud_secrets.ensure_secrets(root, {"version": 1, "values": {}}, free=False)


@needs_crypto
def test_fresh_cloud_setup_generates_a_valid_key_and_never_replaces_it(tmp_path, plain_files):
    values = _ensure(tmp_path)
    assert re.fullmatch(r"[A-Za-z0-9_-]{64}", values[NAME])
    assert values[NAME] != values["SECRET_KEY"]
    assert _ensure(tmp_path)[NAME] == values[NAME]


@needs_crypto
def test_upgrade_adds_an_independent_key_never_a_copy_of_secret_key(tmp_path, plain_files):
    # Rows hashed under SECRET_KEY still match through protections._keys(); coupling the two secrets would
    # make a SECRET_KEY rotation silently change the pinned hash key (coordinator security review).
    secret_key = "upgrade-secret-key-" + "x" * 50
    (tmp_path / "secrets.json").write_text(json.dumps({"version": 1, "values": {"SECRET_KEY": secret_key}}))
    added = _ensure(tmp_path)[NAME]
    assert re.fullmatch(r"[A-Za-z0-9_-]{64}", added) and added != secret_key
    assert json.loads((tmp_path / "secrets.json").read_text())["values"][NAME] == added
    assert _ensure(tmp_path)[NAME] == added


@pytest.mark.parametrize("value", ["too-short", "é" * 40])
def test_an_invalid_existing_key_is_refused_not_rotated(value):
    with pytest.raises(SetupError) as raised:
        cloud_secrets.validate_secrets({NAME: value})
    assert raised.value.code == "invalid_continuity_key"


def test_escrow_contract_and_vps_installer_carry_the_key():
    keys = json.loads((ROOT / "deploy/contracts/continuity.json").read_text(encoding="utf-8"))["keys"]
    assert NAME in keys and NAME in cloud_secrets.CONTINUITY_EXTRA
    script = (ROOT / "scripts/setup-write-environment.sh").read_text(encoding="utf-8")
    (listed,) = re.findall(r"^CONTINUITY_KEY_NAMES=\(([A-Z0-9_\s]+)\)$", script, re.M)
    names = set(listed.split())
    assert NAME in names and names <= set(keys)
    # The check of supplied keys, the fresh write and the upgrade backfill.
    assert script.count('for name in "${CONTINUITY_KEY_NAMES[@]}"; do') == 3

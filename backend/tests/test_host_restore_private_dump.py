"""The host accepts a database dump only when the archive signature names its exact bytes."""
import copy
import importlib.util
from pathlib import Path

import pytest

from apps.backup import outer_manifest
from apps.ed25519 import encode_key, generate_keypair

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/installer/verify-archive-dump.py"
pytestmark = pytest.mark.skipif(not SCRIPT.is_file(), reason="HOST-ONLY: scripts/ is outside the backend image")
ARCHIVE = "11111111-2222-3333-4444-555555555555"


@pytest.fixture
def signed(settings):
    private, public = generate_keypair()
    settings.BACKUP_ARCHIVE_SIGNING_PRIVATE_KEY = encode_key(private)
    settings.BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY = encode_key(public)
    manifest = {"archive_id": ARCHIVE, "note": "caf\u00e9", "main_component": {
        "path": "database.dump", "size_bytes": 9, "ciphertext_sha256": "a" * 64}}
    # The real signer, so a change to the signed bytes breaks this test and not a restore.
    manifest["archive_signature"] = outer_manifest._signature(manifest, [manifest["main_component"]])
    spec = importlib.util.spec_from_file_location("verify_archive_dump", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, manifest, settings.BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY


def check(module, manifest, key, archive=ARCHIVE):
    import json
    return module.signed_dump(json.dumps(manifest).encode(), archive, key)


def test_the_signed_dump_facts_are_returned(signed):
    module, manifest, key = signed
    assert check(module, manifest, key) == ("a" * 64, 9)


def test_changed_facts_another_key_or_another_archive_are_refused(signed):
    module, manifest, key = signed
    changed = copy.deepcopy(manifest)
    changed["main_component"]["ciphertext_sha256"] = "b" * 64
    with pytest.raises(ValueError):
        check(module, changed, key)
    with pytest.raises(ValueError):
        check(module, manifest, encode_key(generate_keypair()[1]))
    with pytest.raises(ValueError):
        check(module, manifest, key, archive="99999999-2222-3333-4444-555555555555")
    unsigned = {name: value for name, value in manifest.items() if name != "archive_signature"}
    with pytest.raises(KeyError):
        check(module, unsigned, key)

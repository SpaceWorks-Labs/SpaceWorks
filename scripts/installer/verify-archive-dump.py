"""Print "<sha256> <bytes>" of the database dump that a deployment archive's signature vouches for.

Root runs this in the pinned backend image with no network, before pg_restore reads the dump as the
database superuser. Standard input is the manifest; the key comes from the server's own settings.
The signed bytes must equal apps.backup.outer_manifest's (tests/test_host_restore_private_dump.py).
"""
import base64
import json
import os
import re
import sys

from apps.ed25519 import decode_key, fingerprint_public_key, verify_bytes

DOMAIN = b"spaceworks-lane-e-outer-manifest-v1\x00"
LIMIT = 64 * 1024 * 1024


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def signed_dump(raw, archive_id, public_text):
    manifest = json.loads(raw)
    signature = manifest.pop("archive_signature")
    public = decode_key(public_text, label="public key", length=32)
    if signature["algorithm"] != "ed25519" or signature["signer_fingerprint"] != fingerprint_public_key(public):
        raise ValueError("Another key signed this archive.")
    body, ledger = canonical(manifest), canonical([manifest["main_component"]])
    payload = DOMAIN + len(body).to_bytes(8, "big") + body + len(ledger).to_bytes(8, "big") + ledger
    verify_bytes(payload, base64.b64decode(signature["value"], validate=True), public)
    main = manifest["main_component"]
    digest, size = main["ciphertext_sha256"], main["size_bytes"]
    if (manifest["archive_id"] != archive_id or main["path"] != "database.dump"
            or not re.fullmatch(r"[0-9a-f]{64}", digest) or type(size) is not int or size < 1):
        raise ValueError("The signed manifest does not describe this archive's database.")
    return digest, size


if __name__ == "__main__":
    try:
        data = sys.stdin.buffer.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise ValueError("The manifest is too large.")
        print(*signed_dump(data, sys.argv[1], os.environ["BACKUP_ARCHIVE_VERIFY_PUBLIC_KEY"]))
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError):
        sys.exit("The archive's database dump is not covered by a valid signature.")

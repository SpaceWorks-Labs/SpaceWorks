from dataclasses import dataclass
import hashlib
import io
import json
from pathlib import Path
import tarfile
from types import SimpleNamespace
import uuid

from apps.backup import outer_manifest
from apps.backup.archive_payload import CONTINUITY_KEYS


SOURCE_HASH = "a" * 64
POSTGRES_MAJOR = 16
SUPPORTED_SOURCE_MAJORS = [14, 15, 16, 17]


@dataclass
class ImportFixture:
    root: Path
    encrypted: Path
    bundle: Path
    manifest_file: Path
    secrets_file: Path
    manifest: dict
    secrets: dict
    members: dict

    @property
    def expected_sha256(self):
        return hashlib.sha256(self.encrypted.read_bytes()).hexdigest()

    def write(self, *, sign=True):
        if sign:
            unsigned = dict(self.manifest)
            unsigned.pop("archive_signature", None)
            ledger = [unsigned["main_component"]]
            self.manifest = unsigned
            self.manifest["archive_signature"] = outer_manifest._signature(
                unsigned, ledger
            )
        manifest_bytes = json.dumps(self.manifest, sort_keys=True).encode()
        secrets_bytes = json.dumps(self.secrets, sort_keys=True).encode()
        self.manifest_file.write_bytes(manifest_bytes)
        self.secrets_file.write_bytes(secrets_bytes)
        payloads = {
            **self.members,
            "manifest.json": manifest_bytes,
            "keys/env.json": secrets_bytes,
        }
        with tarfile.open(self.bundle, "w") as archive:
            for name, payload in payloads.items():
                info = tarfile.TarInfo(name)
                info.size = len(payload)
                archive.addfile(info, io.BytesIO(payload))


def make_import_fixture(tmp_path, *, restore_facts=None):
    root = tmp_path / "import-fixture"
    root.mkdir()
    encrypted = root / "archive.tar.age"
    bundle = root / "archive.tar"
    manifest_file = root / "manifest.json"
    secrets_file = root / "keys-env.json"
    encrypted.write_bytes(b"authenticated age ciphertext")
    database = b"readable main database"
    artifact_id = uuid.uuid4()
    capture_id = uuid.uuid4()
    (root / "database.dump").write_bytes(database)
    secrets = {name: __import__("base64").urlsafe_b64encode(bytes([index + 1]) * 32).decode()
               for index, name in enumerate(CONTINUITY_KEYS)}
    secrets["EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION"] = "1"
    secrets_bytes = json.dumps(secrets, sort_keys=True).encode()
    members = {"database.dump": database}
    if restore_facts is not None:
        members["restore-facts.json"] = json.dumps(restore_facts, sort_keys=True).encode()
    capture = SimpleNamespace(
        capture_id=capture_id,
        population_ids=(7,),
        expected_main_ledger={"fixture": "import-preflight"},
        source_catalog_digest="b" * 64,
        platform_recipients=frozenset({"age1platformfixture"}),
    )
    archive = SimpleNamespace(pk=artifact_id)
    detailed_manifest = {
        "format": "spaceworks-phase5a-v3",
        "snapshot_at": "2026-08-24T00:00:00+00:00",
        "build": {"source_hash": SOURCE_HASH},
        "oci_digest": "sha256:" + "9" * 64,
        "postgres": {
            "source_server_major": POSTGRES_MAJOR,
            "client": f"pg_dump (PostgreSQL) {POSTGRES_MAJOR}.4",
            "supported_source_majors": list(SUPPORTED_SOURCE_MAJORS),
        },
        "recipient_fingerprints": [],
        "storage": {"objects": (restore_facts or {}).get("objects", [])},
        "contents": [
            {"path": path, "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
            for path, raw in sorted({**members, "keys/env.json": secrets_bytes}.items())
        ],
    }
    manifest = outer_manifest.build_outer_manifest(
        archive=archive,
        capture=capture,
        detailed_manifest=detailed_manifest,
        root=root,
    )
    fixture = ImportFixture(
        root=root,
        encrypted=encrypted,
        bundle=bundle,
        manifest_file=manifest_file,
        secrets_file=secrets_file,
        manifest=manifest,
        secrets=secrets,
        members=members,
    )
    fixture.write()
    return fixture


def preflight_kwargs(fixture):
    return {
        "encrypted_file": fixture.encrypted,
        "bundle": fixture.bundle,
        "manifest_file": fixture.manifest_file,
        "continuity_secrets_file": fixture.secrets_file,
        "expected_sha256": fixture.expected_sha256,
    }

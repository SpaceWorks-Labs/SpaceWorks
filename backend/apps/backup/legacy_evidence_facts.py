"""Recover v3 expiry facts from its signed database component without restoring SQL."""

from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
import shutil
from subprocess import DEVNULL, SubprocessError, run
from tempfile import TemporaryFile

from apps.backup.import_preflight import ImportPreflightError
from apps.backup.object_restore_validation import safe_restore_key
from apps.backup.object_restore_versions import ObjectRestoreError

_PHOTOS = "evidence_evidencephoto"
_RETENTION = "evidence_evidenceobjectretentionstate"


def legacy_restore_objects(manifest, contents, *, open_database):
    objects = []
    seen = set()
    for entry in contents:
        path = entry["path"]
        if not path.startswith(("objects/private/", "objects/public_image/")):
            continue
        _, kind, key = path.split("/", 2)
        _claim_key(seen, kind, key)
        objects.append({"bucket_kind": kind, "key": key, "size": entry["size"], "sha256": entry["sha256"]})
    expected = manifest["object_ledgers"][0]["count"]
    if len(objects) < expected:
        # The v3 manifest authenticates the database dump and the total count.
        # Its object digest also covered provider metadata that v3 did not retain.
        with open_database() as database:
            tombstones = _expired_evidence(database)
        for item in tombstones:
            _claim_key(seen, item["bucket_kind"], item["key"])
            objects.append(item)
    if len(objects) != expected:
        raise ImportPreflightError("component_policy", "some legacy object facts cannot be recovered.")
    return objects


def _claim_key(seen, kind, key):
    try:
        if safe_restore_key(key) != key or (kind, key) in seen:
            raise ValueError
    except (ValueError, ObjectRestoreError) as exc:
        raise ImportPreflightError("component_policy", "an archived object key is unsafe or duplicated.") from exc
    seen.add((kind, key))


@contextmanager
def _dump_input(database):
    if isinstance(database, Path):
        with database.open("rb") as source:
            yield source
    else:
        # pg_restore needs a real file descriptor. A tar member's descriptor
        # would point at the surrounding tar, so copy just the verified member.
        with TemporaryFile() as source:
            shutil.copyfileobj(database, source)
            source.seek(0)
            yield source


def _expired_evidence(database):
    try:
        with _dump_input(database) as source, TemporaryFile() as sql:
            run(
                ["pg_restore", "--data-only", "--schema=public", f"--table={_RETENTION}",
                 f"--table={_PHOTOS}", "--file=-"],
                stdin=source, stdout=sql, stderr=DEVNULL, check=True, timeout=3600,
            )
            return _read_expired_evidence(sql)
    except (OSError, SubprocessError, ValueError) as exc:
        raise ImportPreflightError("component_policy", "legacy evidence expiry facts are unreadable.") from exc


def _copy_rows(sql, table, wanted):
    sql.seek(0)
    prefix = f"COPY public.{table} (".encode()
    suffix = b") FROM stdin;"
    for line in sql:
        header = line.rstrip(b"\r\n")
        if header.startswith(prefix) and header.endswith(suffix):
            columns = header[len(prefix):-len(suffix)].decode().split(", ")
            indexes = [columns.index(name) for name in wanted]
            break
    else:
        raise ValueError("The database component has no evidence COPY section.")
    for line in sql:
        row = line.rstrip(b"\r\n")
        if row == b"\\.":
            return
        fields = row.split(b"\t")
        if len(fields) != len(columns):
            raise ValueError("The database component has an invalid COPY row.")
        yield tuple(fields[index].decode() for index in indexes)
    raise ValueError("The evidence COPY section has no terminator.")


def _read_expired_evidence(sql):
    states = {}
    for photo_id, status, stamp, size in _copy_rows(
        sql, _RETENTION, ("evidence_id", "status", "object_expired_at", "expired_size_bytes"),
    ):
        if status != "expired":
            continue
        expired_at = datetime.fromisoformat(stamp)
        expired_size = None if size == r"\N" else int(size)
        if expired_at.tzinfo is None or (expired_size is not None and expired_size < 0) or photo_id in states:
            raise ValueError("The database component has an invalid expiry row.")
        states[photo_id] = (expired_at.isoformat(), expired_size)

    facts = []
    for photo_id, key, owner in _copy_rows(sql, _PHOTOS, ("id", "object_key", "makerspace_id")):
        state = states.pop(photo_id, None)
        if state is None:
            continue
        if not key or "\\" in key or any(ord(character) < 32 for character in key):
            raise ValueError("The database component has an unsafe evidence key.")
        facts.append({
            "bucket_kind": "private", "key": key, "makerspace_id": int(owner), "module_key": "",
            "retention_state": "expired", "object_expired_at": state[0], "expired_size_bytes": state[1],
            "version_id": None, "size": 0, "sha256": "", "metadata": {}, "content_type": "", "headers": {},
        })
    if states:
        raise ValueError("The database component has expiry rows without evidence.")
    return facts

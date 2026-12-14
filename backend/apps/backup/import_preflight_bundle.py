"""Read-only tar and JSON policy checks for deployment import preflight."""

import hashlib
import hmac
import json
from pathlib import Path, PurePosixPath
import re
import tarfile

from apps.backup.digests import DEPLOYMENT_FORMAT_WITH_RESTORE_FACTS
from apps.backup.import_preflight import ImportPreflightError, verify_signed_content_ledger
from apps.backup.legacy_evidence_facts import legacy_restore_objects
from apps.backup.outer_manifest import _digest_json
from apps.backup.object_restore_validation import safe_restore_key
from apps.backup.object_restore_versions import ObjectRestoreError

_DIGEST = re.compile(r"[0-9a-f]{64}")
_RESTORE_FACTS = "restore-facts.json"


def validate_bundle(bundle_path, manifest, manifest_file=None, secrets_file=None):
    try:
        with tarfile.open(bundle_path, mode="r:") as archive:
            members = _regular_members(archive)
            _require_member_json(
                archive, members, "manifest.json", manifest_file, "manifest"
            )
            continuity = _require_member_json(
                archive, members, "keys/env.json", secrets_file, "continuity-secret"
            )
            components = _component_facts(manifest)
            component_paths = {item[0] for item in components}
            allowed = {"manifest.json", "keys/env.json", _RESTORE_FACTS, *component_paths}
            for name in members:
                if name not in allowed and not _is_main_object_member(name):
                    raise ImportPreflightError(
                        "undeclared_member",
                        "the outer bundle contains an undeclared member.",
                    )
            contents = _verify_components(archive, members, components)
            facts = _verify_main_ledgers(archive, members, manifest, contents)
            return facts, list(contents.values()), continuity
    except ImportPreflightError:
        raise
    except (OSError, tarfile.TarError) as exc:
        raise ImportPreflightError(
            "component_policy", "the decrypted outer bundle is unreadable."
        ) from exc


def read_bundle_manifest(bundle_path):
    try:
        with tarfile.open(bundle_path, mode="r:") as archive:
            member = _regular_members(archive).get("manifest.json")
            if member is not None:
                return _read_member_json(archive, member, "manifest")
    except (OSError, tarfile.TarError) as exc:
        raise ImportPreflightError("component_policy", "the decrypted outer bundle is unreadable.") from exc
    raise ImportPreflightError("missing_component", "required member manifest.json is absent.")


def _verify_components(archive, members, components):
    contents = {
        path: {"path": path, "size": member.size, "sha256": _member_sha256(archive, member)}
        for path, member in sorted(members.items(), key=lambda item: PurePosixPath(item[0]))
        if path != "manifest.json"
    }
    for path, expected_size, expected_digest in components:
        item = contents.get(path)
        if item is None:
            raise ImportPreflightError(
                "missing_component", f"declared component {path} is absent."
            )
        if item["size"] != expected_size or not hmac.compare_digest(
            item["sha256"], expected_digest
        ):
            raise ImportPreflightError(
                "component_digest",
                f"declared component {path} does not match its digest.",
            )
    return contents


def _verify_main_ledgers(archive, members, manifest, contents):
    verify_signed_content_ledger(manifest, list(contents.values()))
    object_paths = {path for path in contents if _is_main_object_member(path)}
    if _RESTORE_FACTS not in contents:
        if manifest["format"] == DEPLOYMENT_FORMAT_WITH_RESTORE_FACTS:
            raise ImportPreflightError("missing_component", "the archive has no authenticated restore facts.")
        legacy_restore_objects(
            manifest, list(contents.values()),
            open_database=lambda: archive.extractfile(members["database.dump"]),
        )
        return None
    facts = _read_member_json(archive, members[_RESTORE_FACTS], "restore facts")
    return _verify_object_facts(facts, manifest["object_ledgers"][0], object_paths, contents)


def _verify_object_facts(facts, object_ledger, object_paths, contents):
    if not isinstance(facts, dict) or not isinstance(facts.get("settings"), dict):
        raise ImportPreflightError("component_policy", "the restore facts are invalid.")
    objects = facts.get("objects")
    if not isinstance(objects, list) or len(objects) != object_ledger["count"] or not hmac.compare_digest(
        _digest_json(objects), object_ledger["digest"]
    ):
        raise ImportPreflightError("component_policy", "the object facts differ from the signed ledger.")
    seen = set()
    for item in objects:
        try:
            key = item["key"]
            kind = item["bucket_kind"]
            if not isinstance(key, str) or safe_restore_key(key) != key or kind not in {"private", "public_image"}:
                raise ValueError
            path = f"objects/{kind}/{key}"
            if path in seen:
                raise ValueError
            if item.get("retention_state") == "expired":
                if path in contents:
                    raise ValueError
            elif (
                path not in contents or contents[path]["size"] != item["size"]
                or contents[path]["sha256"] != item["sha256"]
            ):
                raise ValueError
            seen.add(path)
        except (KeyError, TypeError, ValueError, ObjectRestoreError) as exc:
            raise ImportPreflightError("component_digest", "an object differs from its signed facts.") from exc
    if object_paths - seen:
        raise ImportPreflightError("component_policy", "the bundle has undeclared object files.")
    return facts


def _regular_members(archive):
    members = {}
    seen = set()
    for member in archive:
        try:
            name = _member_name(member.name)
        except ValueError as exc:
            raise ImportPreflightError(
                "undeclared_member", "the outer bundle contains an unsafe member."
            ) from exc
        if name in seen:
            raise ImportPreflightError("undeclared_member", "the outer bundle contains a duplicate member.")
        seen.add(name)
        if member.isdir():
            if not _is_allowed_directory(name):
                raise ImportPreflightError(
                    "undeclared_member",
                    "the outer bundle contains an undeclared directory.",
                )
            continue
        if member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) or member.issparse():
            raise ImportPreflightError(
                "undeclared_member",
                "the outer bundle contains an unsafe or duplicate member.",
            )
        members[name] = member
    if any(str(parent) in members for name in seen for parent in PurePosixPath(name).parents):
        raise ImportPreflightError("undeclared_member", "an archive file is an ancestor of another member.")
    return members


def _component_facts(manifest):
    try:
        main = manifest["main_component"]
        if main["path"] != "database.dump":
            raise ValueError
        declared = [
            _component_fact(
                main["path"], main["size_bytes"], main["ciphertext_sha256"]
            )
        ]
        mirrored = [
            _component_fact(item["path"], item["size"], item["sha256"])
            for item in manifest["contents"]
        ]
        if mirrored != declared:
            raise ValueError
        for ledger_name in ("object_ledgers", "content_ledgers"):
            if any(
                type(item.get("count")) is not int or item["count"] < 0
                for item in manifest[ledger_name]
            ):
                raise ValueError
        return declared
    except (KeyError, TypeError, ValueError) as exc:
        raise ImportPreflightError(
            "component_policy",
            "the signed component declarations are invalid or inconsistent.",
        ) from exc


def _component_fact(path, size, digest):
    normalized = _member_name(path)
    if type(size) is not int or size <= 0:
        raise ValueError
    if not isinstance(digest, str) or _DIGEST.fullmatch(digest) is None:
        raise ValueError
    return normalized, size, digest


def _member_name(value):
    if not isinstance(value, str):
        raise ValueError
    stripped = value[2:] if value.startswith("./") else value
    path = PurePosixPath(stripped)
    if (
        not stripped
        or "\\" in stripped
        or path.is_absolute()
        or ".." in path.parts
        or path.as_posix() != stripped
    ):
        raise ValueError
    return stripped


def _is_main_object_member(name):
    return name.startswith("objects/private/") or name.startswith(
        "objects/public_image/"
    )


def _is_allowed_directory(name):
    return name in {".", "keys", "objects"} or (
        name == "objects/private"
        or name.startswith("objects/private/")
        or name == "objects/public_image"
        or name.startswith("objects/public_image/")
    )


def _require_member_json(archive, members, name, external_path, label):
    member = members.get(name)
    if member is None:
        raise ImportPreflightError(
            "missing_component", f"required member {name} is absent."
        )
    embedded = _read_member_json(archive, member, label)
    if external_path is not None and embedded != read_json_file(external_path, label):
        raise ImportPreflightError("component_policy", f"the extracted {label} file differs from the outer bundle.")
    return embedded


def _read_member_json(archive, member, label):
    limit = 1024 * 1024 if label == "continuity-secret" else 64 * 1024 * 1024
    if member.size < 0 or member.size > limit:
        raise ImportPreflightError("component_policy", f"the {label} member exceeds its size limit.")
    source = archive.extractfile(member)
    if source is None:
        raise ImportPreflightError(
            "component_policy", f"the {label} member is unreadable."
        )
    try:
        with source:
            return _decode_json(source.read(), label)
    except OSError as exc:
        raise ImportPreflightError(
            "component_policy", f"the {label} member is unreadable."
        ) from exc


def read_json_file(path, label):
    try:
        return _decode_json(Path(path).read_bytes(), label)
    except OSError as exc:
        raise ImportPreflightError(
            "component_policy", f"the extracted {label} file is unreadable."
        ) from exc


def _decode_json(raw, label):
    def unique_object(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError
            value[key] = item
        return value

    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ImportPreflightError(
            "component_policy", f"the {label} JSON is invalid."
        ) from exc


def _member_sha256(archive, member):
    source = archive.extractfile(member)
    if source is None:
        raise ImportPreflightError(
            "component_policy", "a declared component is unreadable."
        )
    digest = hashlib.sha256()
    with source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()

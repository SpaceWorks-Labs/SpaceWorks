#!/usr/bin/env python3
"""Bind an update's database and host snapshots to the releases and target identity."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
from datetime import datetime, timezone
from tempfile import NamedTemporaryFile

spec = importlib.util.spec_from_file_location("retention_receipts", Path(__file__).with_name("retention-receipts.py"))
receipts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(receipts)

RELEASE = re.compile(r"\d+\.\d+\.\d+-main\.\d+\.[0-9a-f]{12}", re.ASCII)
IDENTITY = re.compile(r"[A-Za-z_][A-Za-z0-9_$]{0,62}\|[1-9][0-9]*(?:\|[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})?")
BACKUP = re.compile(r"(?:pre-update-\d{8}T\d{6}Z-\d+\.(?:sql\.gz|dump)|pre-h1-\d{8}T\d{6}Z-\d+\.dump)")
HOST = re.compile(r"host-config-\d{8}T\d{6}Z-\d+")


def fingerprints(root, backup, host, prior):
    if not BACKUP.fullmatch(backup) or not HOST.fullmatch(host):
        raise ValueError("Unknown pre-update backup paths")
    owner = root.stat().st_uid
    directory = root / "backups"
    receipts.check_private(directory, owner)
    dump, snapshot = directory / backup, directory / host
    if (not receipts.check_private(dump, owner).st_size or not dump.is_file() or not snapshot.is_dir()):
        raise ValueError("Missing backup or host snapshot")
    baseline = directory / (backup + ".state.json")
    if not receipts.check_private(baseline, owner).st_size or not baseline.is_file():
        raise ValueError("Missing pre-update authority and money snapshot")
    result = [receipts.fingerprint(path, owner) for path in (dump, snapshot, baseline)]
    if (not all((snapshot / name).is_file() for name in (".env", "VERSION", "docker-compose.prod.yml", "files"))
            or (snapshot / "VERSION").read_text(encoding="utf-8").strip() != prior.partition("-main.")[0]):
        raise ValueError("Host snapshot does not match the previous release")
    return result


def loss_path(root, backup):
    return root / "backups" / ("before-rollback-" + backup.split(".", 1)[0] + ".loss.json")


def loss_fingerprint(root, backup, *, sync=False):
    path = loss_path(root, backup)
    receipts.check_private(path, root.stat().st_uid)
    if not path.is_file():
        raise ValueError("The post-update report must be a regular file")
    digest = receipts.fingerprint(path, root.stat().st_uid)
    if sync:
        with path.open("rb") as handle:
            os.fsync(handle.fileno())
        receipts.sync_directory(path.parent)
    return digest


def resolution_template(root, record):
    backup = record["backup"]
    if record["loss"] != loss_fingerprint(root, backup):
        raise ValueError("Preserved post-update changes differ from the rollback journal")
    content = loss_path(root, backup).read_bytes()
    report = json.loads(content)
    items = report["reconciliation"]
    if not isinstance(items, list) or (items and (report["schema"], report["backup"]) != (1, backup)):
        raise ValueError("Invalid reconciliation report")
    return {"schema": 1, "backup": backup, "report_sha256": hashlib.sha256(content).hexdigest(),
            "items": [{"table": item["table"], "id": item["id"], "reference": ""} for item in items]}


def validate_resolution(resolution, expected):
    if set(resolution) != set(expected) or any(resolution[field] != expected[field]
                                              for field in ("schema", "backup", "report_sha256")):
        raise ValueError("Resolution must reference the sealed report")
    keys = [(item["table"], item["id"]) for item in expected["items"]]
    references = {}
    for item in resolution["items"]:
        key = (item["table"], item["id"])
        reference = item["reference"]
        if (set(item) != {"table", "id", "reference"} or type(item["id"]) is not int or key in references
                or not isinstance(reference, str) or not reference.strip()
                or not reference.isprintable()):
            raise ValueError("Each item needs one reconciliation reference")
        references[key] = reference
    if set(references) != set(keys) or len(references) != len(keys):
        raise ValueError("Resolution must cover every sealed report item exactly once")
    return {**expected, "items": [{"table": table, "id": key, "reference": references[table, key]}
                                  for table, key in keys]}


def validate(record, repository):
    prior, target, identity, backup = (record[key] for key in ("prior", "target", "identity", "backup"))
    if (record["schema"] != 1 or record["repository"] != repository
            or record["phase"] not in {"prepared", "restoring", "restored", "complete"}
            or not RELEASE.fullmatch(prior) or not RELEASE.fullmatch(target) or prior == target
            or not IDENTITY.fullmatch(identity) or not BACKUP.fullmatch(backup)
            or ((identity.count("|") == 1) != backup.startswith("pre-h1-"))):
        raise ValueError("Invalid rollback record")


def log(root, record, phase, detail=""):
    path = root / "deployment.log"
    descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8") as handle:
        receipts.check_private(path, root.stat().st_uid)
        handle.write(f"{datetime.now(timezone.utc).isoformat()} rollback_{phase} "
                     f"{record['target']} -> {record['prior']} backups/{record['backup']}{detail}\n")
        handle.flush()
        os.fsync(handle.fileno())


def write_record(journal, record):
    with NamedTemporaryFile(mode="w", dir=journal.parent, prefix=".rollback-", delete=False, encoding="utf-8") as handle:
        temporary = Path(handle.name)
        try:
            json.dump(record, handle, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
            os.replace(temporary, journal)
            receipts.sync_directory(journal.parent)
        finally:
            temporary.unlink(missing_ok=True)


def main(action, root, repository, *args):
    root = Path(root)
    journal = root / ".spaceworks-rollback.json"
    if action == "prepare":
        prior, target, identity, backup, host = args
        record = dict(schema=1, repository=repository, phase="prepared", prior=prior, target=target,
                      identity=identity, backup=backup, host=host)
        validate(record, repository)
        record["fingerprints"] = fingerprints(root, backup, host, prior)
        write_record(journal, record)
        return
    receipts.check_private(journal, root.stat().st_uid)
    record = json.loads(journal.read_text(encoding="utf-8"))
    validate(record, repository)
    if action == "verify":
        marker = root / ".spaceworks-version"
        receipts.check_private(marker, root.stat().st_uid, private=False)
        version = marker.read_text(encoding="utf-8").strip()
        if record["phase"] == "complete" or version not in (record["target"], record["prior"]):
            raise ValueError("Rollback does not apply to the installed release")
        if record["fingerprints"] != fingerprints(root, record["backup"], record["host"], record["prior"]):
            raise ValueError("Backup or host configuration changed")
        if record["phase"] != "prepared" and record["loss"] != loss_fingerprint(root, record["backup"]):
            raise ValueError("Preserved post-update changes differ from the rollback journal")
        print(*(record[key] for key in ("prior", "target", "identity", "backup", "host", "phase")))
    elif action == "abort" and record["phase"] == "prepared":
        log(root, record, "aborted")
    elif action in {"reconcile", "reconciliation-status", "complete"}:
        if record["phase"] != "restored":
            raise ValueError("The verified backup must already be restored")
        expected = resolution_template(root, record)
        receipt = record.get("reconciliation_receipt")
        if receipt is not None:
            validate_resolution(receipt["resolution"], expected)
        if action == "reconcile":
            if not expected["items"] or len(args) != 1 or not re.fullmatch(r"[0-9]+", args[0]):
                raise ValueError("No reconciliation is required or host operator is missing")
            resolution = validate_resolution(json.load(sys.stdin.buffer), expected)
            if receipt is not None and receipt["resolution"] != resolution:
                raise ValueError("The reconciliation receipt is already recorded")
            if receipt is None:
                record["reconciliation_receipt"] = {"resolution": resolution, "operator_uid": int(args[0]),
                                                    "recorded_at": datetime.now(timezone.utc).isoformat()}
                log(root, record, "reconciled", f" report_sha256={expected['report_sha256']} operator_uid={args[0]}")
                write_record(journal, record)
        elif expected["items"] and receipt is None:
            if action == "reconciliation-status":
                print(json.dumps(expected, indent=2))
                sys.exit(10)
            raise ValueError("Money reconciliation is still open")
        elif action == "reconciliation-status" and expected["items"]:
            print(expected["report_sha256"])
        elif action == "complete":
            if args != ((expected["report_sha256"],) if expected["items"] else ()):
                raise ValueError("The restored ledger has no verified reconciliation")
            log(root, record, action)
            record["phase"] = action
            write_record(journal, record)
    elif action in {"restoring", "restored"}:
        previous = {"restoring": "prepared", "restored": "restoring"}
        if record["phase"] != previous[action]:
            raise ValueError("Invalid rollback phase transition")
        if action == "restoring":
            record["loss"] = loss_fingerprint(root, record["backup"], sync=True)
        log(root, record, action)
        record["phase"] = action
        write_record(journal, record)
    else:
        raise ValueError("Invalid rollback action")


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except (OSError, ValueError, KeyError, TypeError):
        sys.exit("rollback_backup_unverified: No verified pre-update backup for this deployment, or its rollback record could not be saved.")

#!/usr/bin/env python3
"""Bind an update's database and host snapshots to the releases and target identity."""
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import sys
from datetime import datetime, timezone
from tempfile import NamedTemporaryFile

spec = importlib.util.spec_from_file_location("retention_receipts", Path(__file__).with_name("retention-receipts.py"))
receipts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(receipts)

RELEASE = re.compile(r"\d+\.\d+\.\d+-main\.\d+\.[0-9a-f]{12}", re.ASCII)
IDENTITY = re.compile(r"[A-Za-z_][A-Za-z0-9_$]{0,62}\|[1-9][0-9]*(?:\|[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})?")
# Why rollback is unavailable, with table names only.
REFUSAL = re.compile(r"(?:writes|unclassified)\|[A-Za-z0-9_.$,]{0,4000}", re.ASCII)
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
        raise ValueError("Missing pre-update database watermarks")
    result = [receipts.fingerprint(path, owner) for path in (dump, snapshot, baseline)]
    if (not all((snapshot / name).is_file() for name in (".env", "VERSION", "docker-compose.prod.yml", "files"))
            or (snapshot / "VERSION").read_text(encoding="utf-8").strip() != prior.partition("-main.")[0]):
        raise ValueError("Host snapshot does not match the previous release")
    return result


def validate(record, repository):
    prior, target, identity, backup = (record[key] for key in ("prior", "target", "identity", "backup"))
    if (record["schema"] != 2 or record["repository"] != repository
            or record["phase"] not in {"prepared", "restoring", "restored", "complete"}
            or not RELEASE.fullmatch(prior) or not RELEASE.fullmatch(target) or prior == target
            or not IDENTITY.fullmatch(identity) or not BACKUP.fullmatch(backup)
            or ((identity.count("|") == 1) != backup.startswith("pre-h1-"))):
        raise ValueError("Invalid rollback record")


def check_record_file(info, install):
    # Accept legacy owner-only records and records readable by the install group.
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid not in {0, install.st_uid}
            or info.st_mode & 0o037 or (info.st_mode & 0o040 and info.st_gid != install.st_gid)):
        raise ValueError("Unsafe rollback record or log")


def log(root, record, phase):
    path = root / "deployment.log"
    descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8") as handle:
        install = root.stat()
        fd = handle.fileno()
        check_record_file(os.fstat(fd), install)
        os.fchown(fd, -1, install.st_gid)
        os.fchmod(fd, 0o640)
        handle.write(f"{datetime.now(timezone.utc).isoformat()} rollback_{phase} "
                     f"{record['target']} -> {record['prior']} backups/{record['backup']}\n")
        handle.flush()
        os.fsync(handle.fileno())


def write_record(journal, record):
    with NamedTemporaryFile(mode="w", dir=journal.parent, prefix=".rollback-", delete=False, encoding="utf-8") as handle:
        temporary = Path(handle.name)
        try:
            json.dump(record, handle, sort_keys=True)
            os.fchown(handle.fileno(), -1, journal.parent.stat().st_gid)
            os.fchmod(handle.fileno(), 0o640)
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
        record = dict(schema=2, repository=repository, phase="prepared", prior=prior, target=target,
                      identity=identity, backup=backup, host=host)
        validate(record, repository)
        record["fingerprints"] = fingerprints(root, backup, host, prior)
        write_record(journal, record)
        return
    descriptor = os.open(journal, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, encoding="utf-8") as handle:
        check_record_file(os.fstat(handle.fileno()), root.stat())
        record = json.load(handle)
    validate(record, repository)
    if action == "verify":
        marker = root / ".spaceworks-version"
        receipts.check_private(marker, root.stat().st_uid, private=False)
        version = marker.read_text(encoding="utf-8").strip()
        if record["phase"] == "complete" or version not in (record["target"], record["prior"]):
            raise ValueError("Rollback does not apply to the installed release")
        if record["fingerprints"] != fingerprints(root, record["backup"], record["host"], record["prior"]):
            raise ValueError("Backup or host configuration changed")
        if record.get("activity"):
            proof = "dirty"
        elif "checkpoint" in record:
            proof = "checkpoint"
        else:
            raise ValueError("The deployment has no verified migration checkpoint")
        detail = record.get("refusal", "") if proof == "dirty" else ""
        print(*(record[key] for key in ("prior", "target", "identity", "backup", "host", "phase")), proof,
              *([detail] if REFUSAL.fullmatch(detail) else []))
    elif action in {"checkpoint", "activity"} and record["phase"] == "prepared":
        if record.get("activity") or "checkpoint" in record:
            raise ValueError("The migration checkpoint is already recorded")
        if action == "checkpoint":
            checkpoint = json.load(sys.stdin.buffer)
            if (checkpoint["schema"], checkpoint["backup"]) != (2, record["backup"]):
                raise ValueError("Checkpoint belongs to a different backup")
            record["checkpoint"] = checkpoint
        else:
            record["activity"] = True
            if args and REFUSAL.fullmatch(args[0]):
                record["refusal"] = args[0]
        write_record(journal, record)
    elif action == "abort" and record["phase"] == "prepared":
        log(root, record, "aborted")
    elif action in {"restoring", "restored", "complete"}:
        previous = {"restoring": "prepared", "restored": "restoring", "complete": "restored"}
        if record["phase"] != previous[action] or record.get("activity") or "checkpoint" not in record:
            raise ValueError("Invalid rollback phase transition")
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

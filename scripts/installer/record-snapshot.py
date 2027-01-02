#!/usr/bin/env python3
"""Snapshot/restore topology bytes and POSIX metadata using pinned root tooling.

``snapshot`` prints the SHA-256 of the record file it wrote. ``restore`` given that digest puts back
only those exact bytes, so an older root-owned record file cannot be slipped into its place.
"""
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

NAME = re.compile(r"compose-topology(?:-[a-z-]+)?\.json")
WORK_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def records(directory):
    result = {}
    for path in directory.glob("compose-topology*.json"):
        info = path.lstat()
        if not NAME.fullmatch(path.name) or not stat.S_ISREG(info.st_mode):
            raise ValueError("Unsafe topology record.")
        result[path.name] = path
    return result


def snapshot_directory(ops, target):
    """(directory fd, file name). A bare name means ops/work/<name>/records.json, reached by
    opening ops, work and <name> without following a link: uid 10001 owns ops/work."""
    if "/" not in target:
        if not WORK_NAME.fullmatch(target):
            raise ValueError("Invalid import work name.")
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
        descriptor = os.open(ops, flags)
        try:
            for name in ("work", target):
                child = os.open(name, flags, dir_fd=descriptor)
                os.close(descriptor)
                descriptor = child
        except BaseException:
            os.close(descriptor)
            raise
        return descriptor, "records.json"
    path = Path(target)
    if path.is_symlink():
        raise ValueError("Root-owned snapshot tooling is required.")
    return os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC), path.name


def main():
    action, ops, target, *expected = sys.argv[1:]
    if len(expected) > 1 or (expected and not re.fullmatch(r"[0-9a-f]{64}", expected[0])):
        raise ValueError("Invalid snapshot digest.")
    ops = Path(ops)
    if ops.is_symlink() or os.geteuid() != 0:
        raise ValueError("Root-owned snapshot tooling is required.")
    current = records(ops)
    directory, snapshot = snapshot_directory(ops, target)
    if action == "snapshot":
        value = {}
        for name, path in current.items():
            info = path.stat()
            value[name] = {"bytes": base64.b64encode(path.read_bytes()).decode(),
                           "uid": info.st_uid, "gid": info.st_gid, "mode": stat.S_IMODE(info.st_mode),
                           "atime_ns": info.st_atime_ns, "mtime_ns": info.st_mtime_ns}
        try:
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
            raw = json.dumps(value).encode("utf-8")
            with os.fdopen(os.open(snapshot, flags, 0o600, dir_fd=directory), "wb") as handle:
                os.fchmod(handle.fileno(), 0o600)
                handle.write(raw)
                handle.flush(); os.fsync(handle.fileno())
            os.fsync(directory)
        finally:
            os.close(directory)
        print(hashlib.sha256(raw).hexdigest())
    elif action == "restore":
        try:
            # O_NONBLOCK: a planted FIFO is refused by fstat instead of blocking the open.
            descriptor = os.open(snapshot, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=directory)
        finally:
            os.close(directory)
        with os.fdopen(descriptor, "rb") as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1:
                raise ValueError("Snapshot is not the root-owned private record.")
            os.set_blocking(handle.fileno(), True)
            raw = handle.read()
        if expected and not hmac.compare_digest(hashlib.sha256(raw).hexdigest(), expected[0]):
            raise ValueError("Snapshot is not the one recorded at the start.")
        value = json.loads(raw)
        if any(not NAME.fullmatch(name) for name in value):
            raise ValueError("Unknown snapshot member.")
        # Validate all metadata before changing any record.
        decoded = {}
        for name, entry in value.items():
            decoded[name] = base64.b64decode(entry["bytes"], validate=True)
            if not all(type(entry[key]) is int and entry[key] >= 0 for key in ("uid", "gid", "mode", "atime_ns", "mtime_ns")):
                raise ValueError("Invalid record metadata.")
        for name, raw in decoded.items():
            entry = value[name]
            path = ops / name
            descriptor, temporary = tempfile.mkstemp(dir=ops, prefix=".record-", suffix=".restore-new")
            try:
                with os.fdopen(descriptor, "wb") as handle:
                    handle.write(raw)
                    handle.flush()
                    os.fchown(handle.fileno(), entry["uid"], entry["gid"])
                    os.fchmod(handle.fileno(), entry["mode"])
                    os.fsync(handle.fileno())
                os.utime(temporary, ns=(entry["atime_ns"], entry["mtime_ns"]))
                os.replace(temporary, path)
            finally:
                Path(temporary).unlink(missing_ok=True)
        for name, path in current.items():
            if name not in decoded:
                path.unlink()
    else:
        os.close(directory)
        raise ValueError("Unknown snapshot action.")
    descriptor = os.open(ops, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError):
        sys.exit("Topology snapshot operation failed; keep writers stopped until private recovery completes.")

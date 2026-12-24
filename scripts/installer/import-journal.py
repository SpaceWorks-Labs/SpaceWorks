#!/usr/bin/env python3
"""Durable continuity intent; a retry repairs exact pre-effect state before Compose."""
import importlib.util
import json
import os
from pathlib import Path
import re
import sys


def sibling(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


work_path, root_files = sibling("work-path"), sibling("root-files")
JOURNAL, STAGED = ".spaceworks-import-pending.json", ".spaceworks-import-pending.new"


def sync_parent(directory):
    os.fsync(directory)


def private_file(directory, name):
    """The journal decides what root restores, so only root's own 0600 file counts."""
    descriptor = root_files.open_file(directory, name, {os.getuid()})
    if os.fstat(descriptor).st_mode & 0o077:
        os.close(descriptor)
        raise ValueError("Unsafe continuity journal.")
    return descriptor


def save(directory, name, value):
    with os.fdopen(root_files.create(directory, name), "w", encoding="utf-8") as handle:
        json.dump(value, handle)
        handle.flush(); os.fsync(handle.fileno())


def replace_journal(directory, value):
    """The journal appears whole or not at all; a part file left by a stopped run is thrown away."""
    discard_staged(directory)
    save(directory, STAGED, value)
    os.replace(STAGED, JOURNAL, src_dir_fd=directory, dst_dir_fd=directory)


def discard_staged(directory):
    try:
        os.close(private_file(directory, STAGED))
    except FileNotFoundError:
        return
    os.unlink(STAGED, dir_fd=directory)


def load_journal(directory, ops):
    with os.fdopen(private_file(directory, JOURNAL), encoding="utf-8") as handle:
        value = json.load(handle)
    if (value.get("schema_version") != 1 or not re.fullmatch(r"import-[A-Za-z0-9]+", value["work"])
            or not re.fullmatch(r"\.env\.pre-restore-[0-9TZ-]+", value["backup"])
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", value["image"])
            or not re.fullmatch(r"[0-9a-f]{64}|", value.get("records_sha256", ""))
            or value.get("phase", "configuration") not in {"configuration", "restore_registration"}):
        raise ValueError("Invalid continuity journal.")
    if "restore_id" in value and not re.fullmatch(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", value["restore_id"]):
        raise ValueError("Invalid restore identity.")
    work = ops / "work" / value["work"]
    if work.is_symlink() or not work.is_dir():
        raise ValueError("Missing continuity rollback material.")
    os.close(root_files.open_file(directory, value["backup"]))
    return value, work


def main():
    action, root, ops = sys.argv[1:4]
    ops = Path(ops)
    root_directory = root_files.open_root(root)
    try:
        act(action, root_directory, ops)
        sync_parent(root_directory)
    finally:
        os.close(root_directory)


def act(action, root_directory, ops):
    if action == "begin":
        work, backup, image, *records = sys.argv[4:]
        if Path(work).parent != ops / "work" or len(records) > 1 \
                or not re.fullmatch(r"[0-9a-f]{64}|", "".join(records)):
            raise ValueError("Unsafe rollback material.")
        with os.fdopen(root_files.open_file(root_directory, backup), "rb") as handle:
            os.fsync(handle.fileno())
        os.fsync(root_directory)
        # records.json sits in uid 10001's ops/work: reach it by the non-following walk only.
        directory, name = work_path.walk(str(ops), f"{Path(work).name}/records.json")
        try:
            descriptor = work_path.open_file(directory, name)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            os.fsync(directory)
        finally:
            os.close(directory)
        value = {"schema_version": 1, "work": Path(work).name, "backup": backup, "image": image,
                 "phase": "configuration", "records_sha256": "".join(records)}
        try:
            os.stat(JOURNAL, dir_fd=root_directory, follow_symlinks=False)
        except FileNotFoundError:
            replace_journal(root_directory, value)
        else:
            raise ValueError("An earlier import is still pending.")
    elif action == "read":
        value, work = load_journal(root_directory, ops)
        if value.get("phase") == "restore_registration":
            restore = value.get("restore_id", "unknown")
            sys.exit(f"Restore registration may have committed (restore {restore}). Keep writers stopped; inspect the restore intent and supervised restore journal before recovering keys. Environment-only rollback is refused.")
        # An empty last item: an older release began this import without recording the digest.
        for item in (str(work), value["backup"], value["image"], value.get("records_sha256", "")):
            sys.stdout.buffer.write(item.encode() + b"\0")
    elif action in {"seal", "registered"}:
        value, _ = load_journal(root_directory, ops)
        value["phase"] = "restore_registration"
        if action == "registered":
            restore = sys.argv[4].lower()
            if not re.fullmatch(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", restore):
                raise ValueError("Invalid restore identity.")
            value["restore_id"] = restore
        replace_journal(root_directory, value)
    elif action == "clear":
        load_journal(root_directory, ops)
        discard_staged(root_directory)
        os.unlink(JOURNAL, dir_fd=root_directory)
    else:
        raise ValueError("Unknown continuity journal action.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        sys.exit("Continuity recovery journal is unsafe or incomplete; leave writers stopped and recover its private snapshot.")

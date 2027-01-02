#!/usr/bin/env python3
"""Root's only access below ops/work: walk from the validated OPS_DIR, never following a link.

uid 10001 owns ops/work and may rename or swap anything inside it, so every directory on the
way is opened O_NOFOLLOW relative to the previous one. A swap yields ELOOP/ENOTDIR or a real
directory 10001 already controls, never a host path. No database or host marker is needed.
"""
import hashlib
import hmac
import os
import re
import shutil
import stat
import sys

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def parts(rel):
    names = rel.split("/")
    if not all(NAME.fullmatch(name) for name in names):
        raise ValueError("Unsafe work path.")
    return names


def walk(ops, rel):
    """Return (directory fd, final name) for ops/work/<rel>."""
    *directories, final = parts(rel)
    if not os.path.isabs(ops):
        raise ValueError("The operation directory must be absolute.")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    descriptor = os.open(ops, flags)
    try:
        for name in ("work", *directories):
            child = os.open(name, flags, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor, final


def open_file(directory, name):
    """A regular file only; O_NONBLOCK keeps a planted FIFO from blocking the open."""
    descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=directory)
    if not stat.S_ISREG(os.fstat(descriptor).st_mode):
        os.close(descriptor)
        raise ValueError("Not a regular work file.")
    os.set_blocking(descriptor, True)
    return descriptor


def open_under_work(ops, rel):
    directory, name = walk(ops, rel)
    try:
        return open_file(directory, name)
    finally:
        os.close(directory)


def copy_verified(ops, rel, destination, digest, size):
    """Copy one work file to a new private file while hashing it; keep only the expected bytes."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
    with os.fdopen(open_under_work(ops, rel), "rb") as source:
        with os.fdopen(os.open(destination, flags, 0o600), "wb") as target:
            try:
                seen, total = hashlib.sha256(), 0
                while chunk := source.read(1024 * 1024):
                    total += len(chunk)
                    if total > size:
                        break
                    seen.update(chunk)
                    target.write(chunk)
                if total != size or not hmac.compare_digest(seen.hexdigest(), digest):
                    raise ValueError("The work file is not the expected one.")
                target.flush()
                os.fsync(target.fileno())
            except BaseException:
                os.unlink(destination)
                raise


def remove_tree(parent, name):
    """Remove the directory parent/name bottom-up; non-directories are unlinked, never opened.

    Each directory is opened O_DIRECTORY|O_NOFOLLOW relative to its parent, so an entry swapped
    for a link or a device fails with ELOOP/ENOTDIR in path lookup, before any driver open
    (os.fwalk opens with neither flag and rejects a swap only afterwards).
    """
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
    descriptor = os.open(name, flags, dir_fd=parent)
    try:
        with os.scandir(descriptor) as entries:
            names = [entry.name for entry in entries]
        for entry in names:
            if stat.S_ISDIR(os.stat(entry, dir_fd=descriptor, follow_symlinks=False).st_mode):
                remove_tree(descriptor, entry)
            else:
                os.unlink(entry, dir_fd=descriptor)
    finally:
        os.close(descriptor)
    os.rmdir(name, dir_fd=parent)


def remove(ops, rel, tree=False):
    """Unlink one entry (a missing one is fine); with tree, remove a directory bottom-up."""
    try:
        directory, name = walk(ops, rel)
    except FileNotFoundError:
        return
    try:
        try:
            info = os.stat(name, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            return
        if not stat.S_ISDIR(info.st_mode):
            os.unlink(name, dir_fd=directory)
            return
        if not tree:
            raise ValueError("Refusing to remove a directory.")
        remove_tree(directory, name)
    finally:
        os.close(directory)


def main(argv):
    ops, action, *paths = argv
    if action == "copy" and len(paths) == 4:
        rel, destination, digest, size = paths
        copy_verified(ops, rel, destination, digest, int(size))
        return
    for rel in paths:
        parts(rel)
    if action == "read" and len(paths) == 1:
        with os.fdopen(open_under_work(ops, paths[0]), "rb") as source:
            shutil.copyfileobj(source, sys.stdout.buffer, 1024 * 1024)
    elif action == "remove" and paths:
        for rel in paths:
            remove(ops, rel)
    elif action == "remove-tree" and len(paths) == 1:
        remove(ops, paths[0], tree=True)
    else:
        raise ValueError("Usage: work-path.py OPS_DIR read REL | copy REL NEW_FILE SHA256 BYTES | remove REL... | remove-tree REL")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, RecursionError) as error:
        sys.exit(f"Refused a path below ops/work ({error.__class__.__name__}); nothing outside it was touched.")

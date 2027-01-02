#!/usr/bin/env python3
"""Root's file access in the install directory, which belongs to a less trusted account.

That account can rename or link anything there. So every directory on the way is opened without
following links and held open, each name is used once relative to it, and writes go to a new file
that then takes the name.

  root-files.py ROOT read NAME                  print a file (a real one, owned by root or ROOT's owner)
  root-files.py ROOT create|replace NAME        write standard input as ROOT's owner, mode 0600
"""
import os
import re
import secrets
import shutil
import stat
import sys

NAME = re.compile(r"\.?[A-Za-z0-9][A-Za-z0-9._-]*")
DIRECTORY = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)


def open_root(root):
    root = str(root)
    if not os.path.isabs(root) or os.path.normpath(root) != root:
        raise ValueError("The install directory must be a canonical absolute path.")
    descriptor = os.open("/", DIRECTORY)
    try:
        for name in filter(None, root.split("/")):
            child = os.open(name, DIRECTORY, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = child
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


def checked(name):
    if not NAME.fullmatch(name):
        raise ValueError("Unsafe file name.")
    return name


def open_file(directory, name, owners=None):
    """A regular, singly linked file of an expected owner; a planted pipe cannot block the open."""
    descriptor = os.open(checked(name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=directory)
    info = os.fstat(descriptor)
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or info.st_uid not in (owners or {0, os.getuid(), os.fstat(directory).st_uid})):
        os.close(descriptor)
        raise ValueError("Not a private regular file of this installation.")
    os.set_blocking(descriptor, True)
    return descriptor


def create(directory, name):
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
    return os.open(checked(name), flags, 0o600, dir_fd=directory)


def write(directory, name, source, replace):
    target = f"{name}.new.{secrets.token_hex(8)}" if replace else name
    descriptor = create(directory, target)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            shutil.copyfileobj(source, handle, 1024 * 1024)
            handle.flush()
            owner = os.fstat(directory)
            os.fchown(handle.fileno(), owner.st_uid, owner.st_gid)
            os.fchmod(handle.fileno(), 0o600)
            os.fsync(handle.fileno())
        if replace:
            os.replace(target, name, src_dir_fd=directory, dst_dir_fd=directory)
    except BaseException:
        os.unlink(target, dir_fd=directory)
        raise
    os.fsync(directory)


def main(argv):
    root, action, name = argv
    directory = open_root(root)
    try:
        if action == "read":
            with os.fdopen(open_file(directory, name), "rb") as source:
                shutil.copyfileobj(source, sys.stdout.buffer, 1024 * 1024)
        elif action in {"create", "replace"}:
            write(directory, checked(name), sys.stdin.buffer, action == "replace")
        else:
            raise ValueError("Unknown action.")
    finally:
        os.close(directory)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError) as error:
        sys.exit(f"Refused a file in the install directory ({error.__class__.__name__}); it was not changed.")

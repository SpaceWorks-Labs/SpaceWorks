#!/usr/bin/env python3
"""Persist a generated credential privately, without stdout or secret argv."""
import json
import os
from pathlib import Path
import tempfile
import sys


def main():
    path = Path(sys.argv[1])
    value = {"username": os.environ["SETUP_BOOTSTRAP_USER"],
             "password": os.environ["SETUP_BOOTSTRAP_PASSWORD"], "must_change_password": True}
    from private_files import check_private, make_private
    def check_existing():
        check_private(path)
        if json.loads(path.read_text(encoding="utf-8")) != value:
            raise ValueError("Bootstrap credential file differs or is unsafe.")

    if path.exists() or path.is_symlink():
        check_existing()
        return
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            make_private(temporary)
            json.dump(value, handle)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        # A hard link publishes the complete file without overwriting a
        # credential another setup already created.
        try:
            os.link(temporary, path)
        except FileExistsError:
            check_existing()
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError):
        sys.exit("Cannot safely save the private bootstrap credential; account setup was not started.")

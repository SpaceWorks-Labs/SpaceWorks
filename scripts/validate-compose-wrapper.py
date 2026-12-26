#!/usr/bin/env python3
"""Validate all trusted wrapper inputs before Docker Compose sees them."""

import argparse
import os
from pathlib import Path
import shlex
import sys


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND if (BACKEND / "manage.py").is_file() else Path("/app")))

from apps.backup.host_pointer import PointerError  # noqa: E402
from apps.backup.host_topology_record import TopologyRecordError, validate_compose_wrapper  # noqa: E402

CHANGED = "The settings or a server file changed since they were last applied."
# The words of the check itself, which can come from an older image. A setting that selects other
# Compose files also selects another record, so a missing record is a changed setting too.
CHANGED_ERRORS = ("Compose configuration digest drifted.", "Topology record is missing or unreadable.")


def refusal(error, topology):
    """One sentence for the person at the terminal; never the traceback or a value from the settings."""
    if str(error) not in CHANGED_ERRORS:
        return f"The Compose settings were refused: {error}"
    command = shlex.quote(os.environ.get("SPACEWORKS_SHOWN_INSTALL_DIR", ".") + "/scripts/apply-settings.sh")
    return CHANGED + (f" Run: bash {command}" if topology == "bundled" else "")


def arguments(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--topology", choices=("bundled", "cloud"), required=True)
    parser.add_argument("--static-env", required=True)
    parser.add_argument("--pointer", required=True)
    parser.add_argument("--record", required=True)
    parser.add_argument("--compose-file", action="append", required=True)
    return parser.parse_args(argv)


def main(argv=None):
    args = arguments(argv)
    try:
        validate(args)
    except (TopologyRecordError, PointerError) as error:
        sys.exit(refusal(error, args.topology))


def validate(args):
    validate_compose_wrapper(
        topology=args.topology,
        static_env=args.static_env,
        pointer_file=args.pointer,
        topology_record=args.record,
        compose_files=args.compose_file,
        # A privileged restore may operate a user-owned install. Trust the
        # repository owner's private .env, while pointer/record stay root-owned.
        static_owner_uid=Path(os.environ.get("SPACEWORKS_UPDATE_INSTALL_DIR", ROOT)).stat().st_uid,
    )


if __name__ == "__main__":
    main()

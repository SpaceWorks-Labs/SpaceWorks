#!/usr/bin/env python3
"""The parts of the Tests workflow (tests.yml, decision 2385): which files each job runs.

  test_parts.py write <file>   write the job's @file, from KIND, INDEX, TOTAL and FILES in the environment

KIND ``shard`` and ``rewinds`` are the full run's slices of the files on disk; ``list`` is FILES as planned.
An empty part is an error: pytest given an empty @file collects the whole suite (decision 1528).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2] / "backend"
SHARDS = 24  # decision 1492: each must stay inside the job limit
SLICES = 12  # migration rewinds, one file per job while they fit (decisions 1486, 1528)
WEB_SHARDS = 3  # decision 1516
# The two slowest files run alone (decision 1589); the backend-heavy matrix in tests.yml names the same two.
HEAVY = ("tests/census/test_role_matrix_census_D07.py", "tests/census/test_factory_census_D02.py")


def _discover(root: Path) -> list[str]:
    # Sorted as `LC_ALL=C sort` sorts. tests/tombstone is its own pytest process (its conftest).
    found = (p.relative_to(root).as_posix() for p in (root / "tests").rglob("test_*.py"))
    return sorted(f for f in found if "__pycache__" not in f and not f.startswith("tests/tombstone/"))


def full_parts(root: Path = BACKEND) -> tuple[list[list[str]], list[list[str]]]:
    """(shards, rewind slices). A test that rewinds migrations is never also in a shard."""
    files = _discover(root)
    rewinds = [f for f in files if b"MigrationExecutor" in (root / f).read_bytes()]
    others = [f for f in files if f not in set(rewinds) and f not in HEAVY]
    shards = [others[i::SHARDS] for i in range(SHARDS)]
    slices = [rewinds[i::SLICES] for i in range(SLICES)]
    return [s for s in shards if s], [s for s in slices if s]


def part_files(kind: str, index: int, files: str, root: Path = BACKEND) -> list[str]:
    if kind == "list":
        return files.split()
    shards, slices = full_parts(root)
    parts = {"shard": shards, "rewinds": slices}[kind]
    return parts[index - 1] if 0 < index <= len(parts) else []


def main() -> int:
    if len(sys.argv) != 3 or sys.argv[1] != "write":
        print(__doc__, file=sys.stderr)
        return 2
    files = part_files(os.environ["KIND"], int(os.environ.get("INDEX") or 0), os.environ.get("FILES", ""))
    if not files:
        print("This part was planned with no test files; refusing to run the whole suite instead.", file=sys.stderr)
        return 1
    Path(sys.argv[2]).write_text("".join(f + "\n" for f in files), encoding="utf-8", newline="\n")
    print(f"{len(files)} test files")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/bin/sh
# Usage: sh scripts/bump-version.sh <new-version>
# Updates VERSION, backend/config/settings_schema.py, the OpenAPI snapshot info.version and the
# README badge, and creates docs/release-<new-version>.md from a template when missing.
# Refuses a version that is not strictly higher than the current one. After running it,
# regenerate frontend/src/generated/api.ts if the schema changed (cd frontend && npm run generate:api).
set -eu

new="${1:-}"
root="$(cd "$(dirname "$0")/.." && pwd)"
case "$new" in
  ''|*[!0-9.]*|.*|*.|*..*) echo "usage: bump-version.sh X.Y.Z" >&2; exit 2 ;;
esac
echo "$new" | grep -Eq '^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$' \
  || { echo "error: '$new' is not a semantic version like 1.2.3" >&2; exit 2; }

cd "$root"
py=python3
python3 -c "" >/dev/null 2>&1 || py=python
exec "$py" -B - "$new" <<'PYTHON'
import json
import os
from pathlib import Path
import re
from shutil import copy2, copymode
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path("scripts/ci").resolve()))
from check_version_bump import CARRIERS, check, parse


def update_carrier(relative, pattern, label, version, staged, originals):
    source = originals / relative
    text = source.read_text(encoding="utf-8")
    match = re.search(pattern, text)
    if match is None:
        raise ValueError(f"{relative} is missing {label}.")

    if relative == "README.md":
        text = re.sub(pattern, f"badge/version-{version}-", text)
        text = re.sub(r'alt="Version [0-9.]+?"', f'alt="Version {version}"', text)
    else:
        text = text[:match.start(1)] + version + text[match.end(1):]
    if relative == "frontend/openapi-schema.json" and json.loads(text)["info"]["version"] != version:
        raise ValueError(f"{relative} is missing the expected info.version carrier.")

    target = staged / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")
    copymode(source, target)


def bump(version):
    root = Path.cwd()
    old = (root / "VERSION").read_text(encoding="utf-8").strip()
    old_version = parse(old)
    if old_version is None or parse(version) <= old_version:
        raise ValueError(f"{version} is not strictly higher than the current VERSION {old}")

    notes = f"docs/release-{version}.md"
    existing_notes = (root / notes).exists()
    carriers = [relative for relative, _, _ in CARRIERS]
    with TemporaryDirectory(prefix=".version-bump-", dir=root) as directory:
        staged = Path(directory) / "staged"
        originals = Path(directory) / "originals"
        for relative in [*carriers, "VERSION"]:
            destination = originals / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            copy2(root / relative, destination)

        for relative, pattern, label in CARRIERS:
            update_carrier(relative, pattern, label, version, staged, originals)
        (staged / "VERSION").write_text(version + "\n", encoding="utf-8", newline="\n")
        copymode(originals / "VERSION", staged / "VERSION")
        draft = staged / notes
        draft.parent.mkdir()
        if existing_notes:
            copy2(root / notes, draft)
        else:
            draft.write_text(
                f"# SpaceWorks {version}\n\nSummary of this release in one or two sentences.\n\n"
                "## For members and makerspaces\n\n- \n\n## For administrators and self-hosters\n\n- \n",
                encoding="utf-8", newline="\n",
            )
        errors = check(staged, old, None)
        if errors:
            raise ValueError("\n".join(f"{relative}: {message}" for relative, message in errors))

        # Publish VERSION last so a retry can finish if the process is interrupted.
        published = []
        try:
            for relative in [*carriers, *([] if existing_notes else [notes]), "VERSION"]:
                os.replace(staged / relative, root / relative)
                published.append(relative)
        except OSError:
            for relative in reversed(published):
                if relative == notes:
                    (root / relative).unlink()
                else:
                    os.replace(originals / relative, root / relative)
            raise

    if not existing_notes:
        print(f"created {notes} (fill it in)")
    print(f"bumped {old} -> {version}")


try:
    bump(sys.argv[1])
except (OSError, ValueError, KeyError) as exc:
    sys.exit(f"error: {exc}")
PYTHON

#!/usr/bin/env python3
"""Private install journal: validate interrupted work before trusting saved answers."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import stat
import sys

MARKER = ".spaceworks-install.json"
RELEASE = r"[0-9]+\.[0-9]+\.[0-9]+-main\.[0-9]+\.[0-9a-f]{12}"
PHASES = ("copying", "copied", "environment", "services", "configured", "complete")
SETTINGS = ".env"
# Made once by setup; data written under them is unreadable with another value. The owner may correct
# every other setting between two runs, as setup's own messages ask, so only these are bound.
FIXED_SETTINGS = (
    "SECRET_KEY", "API_CLIENT_ENC_KEY", "AUDIT_MAC_MASTER_KEY", "PII_MASTER_KEY", "PII_SEARCH_HASH_KEY",
    "ACCOUNT_PII_MASTER_KEY", "PUSH_TOKEN_HMAC_KEY", "MESSAGING_RECIPIENT_HASH_KEY", "EVENT_STATION_PIN_PEPPER",
    "EVENT_REGISTRATION_CREDENTIAL_KEYS", "EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY",
    "BACKUP_ARCHIVE_SIGNING_PRIVATE_KEY", "POSTGRES_PASSWORD", "MINIO_ROOT_USER", "MINIO_ROOT_PASSWORD",
)


class Refused(ValueError):
    """A refusal whose text is written for the owner: the reason and one next step, never a value."""


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def fixed_settings(path):
    """Digest of each bound setting; the last assignment of a name wins, as in env-file.sh."""
    found = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"\s*(?:export\s+)?([A-Z][A-Z0-9_]*)\s*=\s*(.*?)\s*$", line)
        if match and match[1] in FIXED_SETTINGS:
            value = match[2]
            if len(value) > 1 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            found[match[1]] = hashlib.sha256(value.encode()).hexdigest()
    return found


def private_digests(directory):
    names = [name for name in (SETTINGS, ".spaceworks-answers", ".spaceworks-layer") if (directory / name).is_file()]
    return {name: fixed_settings(directory / name) if name == SETTINGS else digest(directory / name) for name in names}


def private_file(path):
    from private_files import check_private
    try:
        return check_private(path)
    except FileNotFoundError:
        raise Refused(f"{path.name} is missing from the install folder. Put it back, then run the installer again.") from None
    except (OSError, ValueError):
        raise Refused(f"{path.name} must be a regular file (not a link) that belongs to you and that only you can read. "
                      f"Put that right (chmod 600 {path.name}), then run the installer again.") from None


def atomic_write(path, value):
    from private_files import write_private
    write_private(path, json.dumps(value, sort_keys=True).encode() + b"\n")


def put_back(source, file):
    from private_files import flush_folder
    file.parent.mkdir(parents=True, exist_ok=True)
    temporary = file.with_name(file.name + ".new")
    shutil.copy2(source, temporary)
    with temporary.open("rb+") as handle:
        os.fsync(handle.fileno())
    os.replace(temporary, file)
    flush_folder(file.parent)


def read_journal(root):
    private_file(root / MARKER)
    value = json.loads((root / MARKER).read_text(encoding="utf-8"))
    if (value.get("schema_version") != 1 or value.get("phase") not in PHASES
            or not re.fullmatch(RELEASE, value.get("release", ""))
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+", value.get("repository", ""))):
        raise Refused(f"{MARKER} is not an install journal of this product. Keep this folder: its settings file (.env) holds "
                      "the keys of the data already made. Put the journal back from a copy, or ask for help, before you install again.")
    if value.get("root") != str(root):
        raise Refused("This unfinished install was moved here from another folder. Move it back, then run the installer again.")
    return value


def resume_command(value):
    """The one command that continues the unfinished install in this folder, whichever release is newest.

    A folder of root is continued as root. sudo drops settings given before it, so env sets them after it.
    Empty for a prepared free profile: the installer has nothing left to do there.
    """
    free = value.get("profile") == "free"
    if free and value["phase"] == "complete":
        return ""
    repository = value["repository"]
    folder = "" if value["root"] == "/opt/spaceworks" else f" SPACEWORKS_DIR={shlex.quote(value['root'])}"
    fork = "" if repository == "SpaceWorks-Labs/SpaceWorks" else f" --repo {repository}"
    by_sudo = value.get("owner") == 0 and (os.environ.get("SUDO_USER") or (hasattr(os, "getuid") and os.getuid() != 0))
    return (f"curl -fsSL https://github.com/{repository}/releases/latest/download/install.sh | {'sudo env ' if by_sudo else ''}"
            f"SPACEWORKS_VERSION={value['release']}{folder} sh -s -- --resume{fork}{' --profile free' if free else ''}")


def identify(root, repository, release):
    value = read_journal(root)
    if value["repository"] != repository or value["release"] != release:
        raise Refused(f"This folder holds an unfinished install of release {value['release']}. Continue it with:\n"
                      f"  {resume_command(value)}")
    return value


def recover_copy(root, source, repository, release):
    """Before a resume: drop what an interrupted copy left half-written, and put back a file that is lost.

    While the phase is "copying" nothing of the release has run and the copy is made again. Later a file
    is lost when it is gone, or empty as a power cut leaves it. Any other file that differs may be
    somebody's edit, so it stays and validate() refuses it by name.
    """
    value = identify(root, repository, release)
    owner = root.stat().st_uid
    answers = value.get("private", {}).get(".spaceworks-answers")
    expected = {**value["files"], **({".spaceworks-answers": answers} if answers and value.get("answers_b64") else {})}
    for relative, wanted in expected.items():
        file = root / relative
        if ".." in Path(relative).parts or Path(relative).is_absolute() or file.parent.resolve() != file.parent:
            continue
        ours = file.is_file() and not file.is_symlink() and file.stat().st_uid == owner
        if value["phase"] == "copying":
            if ours and digest(file) != wanted:
                file.unlink()
        elif not file.exists() and not file.is_symlink() or ours and not file.stat().st_size and wanted != hashlib.sha256().hexdigest():
            if relative not in value["files"]:
                file.unlink(missing_ok=True)
            elif digest(source / relative) == wanted:
                put_back(source / relative, file)
    if value["phase"] != "copying":
        restore_answers(root, value)


def validate(root, repository, release, check_private=True, copy_is_done=False):
    value = identify(root, repository, release)
    changed = []
    for relative, expected in value["files"].items():
        file = root / relative
        if value["phase"] == "copying" and not copy_is_done and not file.exists() and not file.is_symlink():
            continue
        if (not relative or Path(relative).is_absolute() or ".." in Path(relative).parts
                or file.is_symlink() or not file.is_file() or digest(file) != expected):
            changed.append(relative)
    if changed:
        are, files, they, them = ("are", "files", "they were", "them") if len(changed) > 1 else ("is", "file", "it was", "it")
        raise Refused(f"{', '.join(changed)} {are} not the {files} of release {release}, and {they} not overwritten. "
                      f"Move {them} to another folder, then run the installer again with --resume.")
    if value.get("owner") != root.stat().st_uid:
        raise Refused("The install folder belongs to another user than when the install began. Give it back "
                      "to that user (chown), then run the installer again as that user.")
    for name, expected in (value.get("private", {}) if check_private else {}).items():
        if name not in {".env", ".spaceworks-answers", ".spaceworks-layer"}:
            raise ValueError("Unknown private install artifact.")
        file = root / name
        # Setup removes the answers itself once the first account and areas exist.
        absent_is_fine = value["phase"] == "copying" or (name == ".spaceworks-answers" and value["phase"] in {"configured", "complete"})
        if absent_is_fine and not file.exists() and not file.is_symlink():
            continue
        if name != ".spaceworks-layer":
            private_file(file)
        if name == SETTINGS:
            present = fixed_settings(file)
            changed = [key for key, value in expected.items() if present.get(key) != value]
            if changed:
                raise Refused(f"These keys of the settings file were changed or removed: {', '.join(changed)}. "
                              "Put their first values back; every other setting may be corrected.")
        elif file.is_symlink() or digest(file) != expected:
            raise Refused(f"{name} was changed after setup saved it. Put the saved file back, then run the installer again.")
    if value["phase"] == "copying" and (root / ".env").exists():
        raise Refused("A settings file appeared before the release files were copied. Move it to another folder, "
                      "then run the installer again with --resume.")
    return value


def restore_answers(root, value):
    """Setup needs the answers until it is configured; the journal holds them for a copy that was lost."""
    target, wanted = root / ".spaceworks-answers", value.get("private", {}).get(".spaceworks-answers")
    if (target.exists() or target.is_symlink() or not wanted or not value.get("answers_b64")
            or PHASES.index(value["phase"]) >= PHASES.index("configured")):
        return
    raw = base64.b64decode(value["answers_b64"], validate=True)
    if hashlib.sha256(raw).hexdigest() != wanted:
        raise ValueError("Saved answer recovery digest differs.")
    from private_files import write_private
    write_private(target, raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "create", "validate", "phase", "status", "restore-answers", "validate-source", "recover-copy", "resume-command"))
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--release", required=True)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--phase", choices=PHASES, default="copied")
    args = parser.parse_args()
    root = args.root.absolute()
    if root.is_symlink() or root.resolve() != root or not root.is_dir():
        raise ValueError("Install root must be a canonical directory.")
    if args.action == "resume-command":
        print(resume_command(read_journal(root)))
        return
    if not re.fullmatch(RELEASE, args.release):
        raise ValueError("Install journal requires a pinned main release.")
    if args.action in {"prepare", "create"}:
        source = args.source if args.action == "prepare" else root
        if source is None:
            raise ValueError("Prepare requires the verified source directory.")
        if (root / MARKER).exists():
            raise ValueError("Install journal already exists.")
        files = {}
        for file in source.rglob("*"):
            relative = file.relative_to(source).as_posix()
            if relative in {MARKER, ".spaceworks-answers", ".env"}:
                continue
            if file.is_symlink():
                raise ValueError("Install source contains a symlink.")
            if file.is_file():
                files[relative] = digest(file)
        value = {"schema_version": 1, "root": str(root), "repository": args.repository,
                 "release": args.release, "commit_suffix": args.release.rsplit(".", 1)[1],
                 "owner": root.stat().st_uid, "files": files, "phase": "copying" if args.action == "prepare" else "copied"}
        metadata = json.loads((source / ".spaceworks-release.json").read_text())
        if (metadata.get("schema_version") != 1 or metadata.get("release") != args.release or metadata.get("repository") != args.repository
                or not re.fullmatch(r"[0-9a-f]{40}", metadata.get("commit", ""))
                or not metadata["commit"].startswith(value["commit_suffix"])
                or not re.fullmatch(r"[0-9a-f]{64}", metadata.get("archive_sha256", ""))):
            raise ValueError("Verified source metadata is missing or differs.")
        value.update({key: metadata[key] for key in ("commit", "archive_sha256")})
        value["private"] = private_digests(source)
        if os.environ.get("SPACEWORKS_DEPLOYMENT_PROFILE") == "free":
            value["profile"] = "free"
        if (source / ".spaceworks-answers").is_file():
            value["answers_b64"] = base64.b64encode((source / ".spaceworks-answers").read_bytes()).decode()
    else:
        if args.action == "recover-copy":
            recover_copy(root, args.source, args.repository, args.release)
        value = validate(root, args.repository, args.release, check_private=args.action != "phase",
                         copy_is_done=args.action == "phase" and args.phase != "copying")
    if args.action == "status":
        print(value["phase"])
    elif args.action == "restore-answers":
        restore_answers(root, value)
    elif args.action == "validate-source":
        if args.source is None:
            raise ValueError("Missing verified source.")
        for name, expected in value["files"].items():
            candidate = args.source / name
            if candidate.is_symlink() or not candidate.is_file() or digest(candidate) != expected:
                raise ValueError("Resume requires the exact verified release bytes.")
    elif args.action in {"prepare", "create", "phase"}:
        if args.action == "phase":
            value["phase"] = args.phase
            value["private"] = private_digests(root)
        if value["phase"] == "complete":
            value.pop("answers_b64", None)
        atomic_write(root / MARKER, value)


if __name__ == "__main__":
    try:
        main()
    except Refused as refusal:
        sys.exit(f"The unfinished install was not continued. {refusal}")
    except (OSError, ValueError, KeyError, TypeError):
        sys.exit("Install journal validation failed; keep the private state and retry the exact release as its owner.")

"""Install and launch release-matched recovery code independently of deployment data."""

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import sys
import tarfile
from tempfile import TemporaryDirectory


BASE = Path("/usr/local/lib/spaceworks/recovery")
RELEASE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-main\.[0-9]+\.[0-9a-f]{12})?")
COMMANDS = {"restore": "restore.sh", "import-backup": "import-backup.sh",
            "retention": "installer/retention-run.sh"}
SCANNER_LAYER = "docker-compose.scanner.yml"
# Added to the set after the first protected generations were installed. A generation that names
# one of these in its own copy of this file must hold it; an older generation stays usable.
LATER_FILES = {
    "scripts/installer/env-file.sh": "env-file.sh",
    "scripts/installer/retention-run.sh": "retention-run.sh",
    "scripts/installer/restore-private.sh": "restore-private.sh",
    "scripts/installer/verify-archive-dump.py": "verify-archive-dump.py",
    "scripts/installer/root-files.py": "root-files.py",
}
FILES = {
    "docker-compose.prod.yml", SCANNER_LAYER,
    *(f"docker/compose.{name}.yml" for name in (
        "build", "tls", "saas", "api-only", "api-only-edge", "external-storage",
        "external-db", "external-redis", "no-redis", "control-tunnel", "cloudflared",
    )),
    *(f"scripts/{name}" for name in (
        "restore.sh", "import-backup.sh", "restore-database-identity.py", "restore-database-identity.sh",
        "restore-database-ops.sh", "spaceworks-compose.sh", "spaceworks-repository.sh",
        "compose-deployment.sh", "validate-compose-wrapper.py", "configure-compose-wrapper.py",
        "setup-host-orchestration.sh",
    )),
    *(f"scripts/installer/{name}" for name in (
        "restore-owner.sh", "restore-work.sh", "restore-terminal.py", "capacity.sh", "capacity.py",
        "capacity-metrics.py", "external-restore-db.py", "retention.sh", "retention.py",
        "retention-receipts.py", "host-paths.sh", "import-environment.sh", "import-journal.py",
        "record-snapshot.py", "setup-lock.sh", "recovery-toolchain.py", "work-path.py",
        "merge-continuity.py", "env-file.sh", "retention-run.sh",
        "restore-private.sh", "verify-archive-dump.py", "root-files.py",
    )),
}


def trusted(path, *, directory=False):
    for entry in (path, *path.parents):
        info = entry.lstat()
        want_directory = directory or entry != path
        expected = stat.S_ISDIR if want_directory else stat.S_ISREG
        if (not expected(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022
                or (not want_directory and info.st_nlink != 1)):
            raise ValueError("Recovery code requires protected root-owned paths")


def install_directory(root):
    root = Path(root)
    if not root.is_absolute() or root.resolve(strict=True) != root or root == Path("/"):
        raise ValueError("Recovery needs a canonical installation path")
    info = root.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o022:
        raise ValueError("The installation directory is writable by other users")
    return root


def generation(base, root, release):
    if not RELEASE.fullmatch(release):
        raise ValueError("Invalid recovery release")
    return base / hashlib.sha256(os.fsencode(root)).hexdigest() / release


def release_coordinates(release, repository, backend_image="", frontend_image=""):
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repository):
        raise ValueError("Invalid recovery repository")
    owner = repository.split("/", 1)[0].lower()
    image_prefix = f"ghcr.io/{owner}/spaceworks-"
    coordinates = {
        "SPACEWORKS_REPOSITORY": repository,
        "MAKERSPACE_BACKEND_IMAGE": backend_image or image_prefix + "backend",
        "MAKERSPACE_FRONTEND_IMAGE": frontend_image or image_prefix + "frontend",
        "MAKERSPACE_IMAGE_TAG": release,
    }
    for image in (coordinates["MAKERSPACE_BACKEND_IMAGE"], coordinates["MAKERSPACE_FRONTEND_IMAGE"]):
        if not re.fullmatch(r"[a-z0-9][a-z0-9._:/-]*[/][a-z0-9._/-]+", image):
            raise ValueError("Invalid image repository for recovery")
    return coordinates


def install(base, root, release, archive, digest, repository, backend_image="", frontend_image=""):
    coordinates = release_coordinates(release, repository, backend_image, frontend_image)
    target = generation(base, root, release)
    # Check parents before creating any child. Never populate an existing user-owned path.
    for directory in reversed((target.parent, *target.parent.parents)):
        directory.mkdir(mode=0o755, exist_ok=True)
        trusted(directory, directory=True)
    with TemporaryDirectory(prefix=".recovery-", dir=target.parent) as work:
        work = Path(work)
        verified_archive = work / "archive.tar.gz"
        h = hashlib.sha256()
        with Path(archive).open("rb") as source, verified_archive.open("xb") as output:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                h.update(chunk)
                output.write(chunk)
        if h.hexdigest() != digest:
            raise ValueError("Recovery archive differs from the verified release")
        stage = work / "runtime"
        stage.mkdir(mode=0o755)
        seen = set()
        with tarfile.open(verified_archive, "r:gz") as bundle:
            for member in bundle:
                relative = PurePosixPath(*PurePosixPath(member.name).parts[1:]).as_posix()
                if relative not in FILES:
                    continue
                if not member.isfile() or member.issparse() or relative in seen or member.size > 1024 * 1024:
                    raise ValueError("Invalid recovery archive entry")
                seen.add(relative)
                destination = stage / relative
                destination.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
                with destination.open("xb") as result, bundle.extractfile(member) as source:
                    shutil.copyfileobj(source, result)
                destination.chmod(0o755 if relative.endswith(".sh") else 0o644)
        if seen != FILES:
            raise ValueError("Incomplete recovery toolchain")
        (stage / "coordinates.json").write_text(json.dumps(coordinates), encoding="utf-8")
        if target.exists() or target.is_symlink():
            trusted(target, directory=True)
            for relative in (*FILES, "coordinates.json"):
                trusted(target / relative)
                if (target / relative).read_bytes() != (stage / relative).read_bytes():
                    raise ValueError("Recovery release already exists with different content")
        else:
            stage.rename(target)
        launcher = work / "run.py"
        shutil.copyfile(target / "scripts/installer/recovery-toolchain.py", launcher)
        launcher.chmod(0o644)
        launcher.replace(base / "run.py")


def verified_generation(base, root, release):
    code = generation(base, root, release)
    for relative in (FILES - {SCANNER_LAYER} - set(LATER_FILES)) | {"coordinates.json"}:
        trusted(code / relative)
    named = (code / "scripts/installer/recovery-toolchain.py").read_text(encoding="utf-8")
    for relative, name in LATER_FILES.items():
        if (code / relative).exists() or (code / relative).is_symlink() or f'"{name}"' in named:
            trusted(code / relative)
    # A protected generation installed before scanner support remains usable after
    # rollback. The current launcher still requires the overlay for newer code.
    scanner = code / SCANNER_LAYER
    selector = code / "scripts/compose-deployment.sh"
    if scanner.exists() or scanner.is_symlink() or SCANNER_LAYER in selector.read_text(encoding="utf-8"):
        trusted(scanner)
    coordinates = json.loads((code / "coordinates.json").read_text(encoding="utf-8"))
    if coordinates["MAKERSPACE_IMAGE_TAG"] != release:
        raise ValueError("Recovery image release differs from the deployment")
    return code, coordinates


def recovery_command(base, command, root, args):
    marker = root / ".spaceworks-version"
    with os.fdopen(os.open(marker, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), encoding="utf-8") as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid not in {0, root.stat().st_uid} or info.st_mode & 0o022:
            raise ValueError("The deployment release marker is unsafe")
        release = source.read(128).strip()
    code, coordinates = verified_generation(base, root, release)
    entry = code / "scripts" / COMMANDS[command]
    trusted(entry)
    environment = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                   "SPACEWORKS_UPDATE_INSTALL_DIR": str(root),
                   "SPACEWORKS_RECOVERY_CODE_ROOT": str(code),
                   **coordinates}
    for name in ("BACKUP_AGE_IDENTITY_FILE", "SPACEWORKS_RESTORE_REPLACE"):
        if name in os.environ:
            environment[name] = os.environ[name]
    if command == "import-backup" and args and args[0] != "--recover-environment":
        args = [str(Path(args[0]).absolute()), *args[1:]]
    return ["/bin/bash", str(entry), *args], environment


def main():
    operation, directory, *args = sys.argv[1:]
    root = install_directory(directory)
    if operation == "verify-parent":
        trusted(BASE.parent.parent, directory=True)
        return
    if operation == "verify":
        trusted(BASE / "run.py")
        _, coordinates = verified_generation(BASE, root, args[0])
        if coordinates != release_coordinates(*args):
            raise ValueError("Recovery generation differs from the selected release")
        return
    if os.geteuid() != 0:
        raise ValueError("Run the recovery toolchain with sudo")
    if operation in {"install", "install-mounted"}:
        os.umask(0o022)
        base = BASE if operation == "install" else Path("/recovery-host-lib/spaceworks/recovery")
        install(base, root, *args)
    else:
        command, environment = recovery_command(BASE, operation, root, args)
        os.chdir(root)
        os.execve(command[0], command, environment)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, IndexError, tarfile.TarError):
        sys.exit("Recovery toolchain refused. Use the matching verified installer to provision recovery tools.")

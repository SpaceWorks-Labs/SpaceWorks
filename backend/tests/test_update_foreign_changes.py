"""A continued update tells its own writes from changes by hand (review H-F1 to H-F3)."""

import subprocess

import pytest

from tests.update_harness import BASH, ROOT, posix

pytestmark = pytest.mark.skipif(not BASH or not (ROOT / "scripts/update.sh").exists(), reason="requires bash and repository scripts")

HELPERS = r'''
die() { printf '%s\n' "$*" >&2; exit 1; }
warn() { printf '%s\n' "$*" >&2; }
UPDATE_SCRIPT_DIR="$1/scripts"; ROOT="$2"; HOST_CONFIG_BACKUP_DIR="$2/snapshot"
source "$UPDATE_SCRIPT_DIR/spaceworks-repository.sh"
source "$UPDATE_SCRIPT_DIR/install-host-bundle.sh"
source "$UPDATE_SCRIPT_DIR/installer/update-resume.sh"
'''


def shell(folder, program):
    result = subprocess.run([BASH, "-c", HELPERS + program, "bash", posix(ROOT), posix(folder)], cwd=folder,
                            capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=600)
    return result


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def written_by_update(folder, name, before, now):
    write(folder / "snapshot/.env", before)
    write(folder / ".env", now)
    result = shell(folder, f'update_wrote_setting {name} "$HOST_CONFIG_BACKUP_DIR/.env"')
    assert result.returncode in (0, 1), result.stderr
    return result.returncode == 0


@pytest.mark.parametrize("name, before, now, own", [
    ("TOMBSTONED_APPS", "TOMBSTONED_APPS=updates\n", "TOMBSTONED_APPS=\n", True),
    ("TOMBSTONED_APPS", "TOMBSTONED_APPS=payments,updates\n", "TOMBSTONED_APPS=payments\n", True),
    ("TOMBSTONED_APPS", "TOMBSTONED_APPS=payments,updates\n", "TOMBSTONED_APPS=\n", False),
    ("TOMBSTONED_APPS", "TOMBSTONED_APPS=updates\n", "TOMBSTONED_APPS=events\n", False),
    ("TOMBSTONED_APPS", "TOMBSTONED_APPS=updates\n", "", False),
    ("SPACEWORKS_REPOSITORY", "SPACEWORKS_REPOSITORY=SpaceWorks-HQ/SpaceWorks\n",
     "SPACEWORKS_REPOSITORY=SpaceWorks-Labs/SpaceWorks\n", True),
    ("SPACEWORKS_REPOSITORY", "", "SPACEWORKS_REPOSITORY=SpaceWorks-Labs/SpaceWorks\n", True),
    ("SPACEWORKS_REPOSITORY", "", "SPACEWORKS_REPOSITORY=someone/else\n", False),
    ("SPACEWORKS_REPOSITORY", "SPACEWORKS_REPOSITORY=a/b\n", "SPACEWORKS_REPOSITORY=someone/else\n", False),
    ("MAKERSPACE_BACKEND_IMAGE", "MAKERSPACE_BACKEND_IMAGE=ghcr.io/spaceworks-hq/spaceworks-backend\n",
     "MAKERSPACE_BACKEND_IMAGE=ghcr.io/spaceworks-labs/spaceworks-backend\n", True),
    ("MAKERSPACE_BACKEND_IMAGE", "MAKERSPACE_BACKEND_IMAGE=registry.example/a\n",
     "MAKERSPACE_BACKEND_IMAGE=registry.example/b\n", False),
    ("MAKERSPACE_FRONTEND_IMAGE", "", "MAKERSPACE_FRONTEND_IMAGE=registry.example/b\n", False),
    ("MAKERSPACE_FRONTEND_IMAGE", "MAKERSPACE_FRONTEND_IMAGE=registry.example/a\n", "", False),
])
def test_only_the_value_the_update_writes_is_its_own(tmp_path, name, before, now, own):
    assert written_by_update(tmp_path, name, before, now) is own


def test_server_files_changed_by_hand_are_the_ones_named(tmp_path):
    stage, root = tmp_path / "stage", tmp_path / "root"
    listed = shell(tmp_path, 'host_bundle_files; printf "%s\\n" "${HOST_BUNDLE_FILES[@]}"').stdout.split()
    for name in listed:
        write(stage / name, f"new {name}\n")
    untouched, applied, edited, deleted = listed[:4]
    for name, text in ((untouched, "old\n"), (applied, f"new {applied}\n"), (edited, "by hand\n")):
        write(root / name, text)
    write(root / "scripts/retired.sh", "by hand\n")
    for name in (untouched, applied, edited, deleted, "scripts/retired.sh", "gone-with-the-release"):
        write(root / "snapshot" / name, "old\n")
    write(root / "snapshot/files", "".join(f"present {name}\n" for name in (
        untouched, applied, edited, deleted, "scripts/retired.sh", "gone-with-the-release", ".env")))
    write(root / ".env", "CHANGED=yes\n")
    result = shell(root, f'record_incoming_files "{posix(stage)}" && changed_server_files')
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == [edited, deleted, "scripts/retired.sh"]


@pytest.mark.parametrize("given, passed_on", [("1", "1"), ("0", ""), ("no", ""), ("false", ""), ("", "")])
def test_the_installer_passes_on_only_an_explicit_yes(tmp_path, given, passed_on):
    line, = [text for text in (ROOT / "scripts/installer/install-finish.sh").read_text(encoding="utf-8").splitlines()
             if "SPACEWORKS_ACCEPT_CHANGES=" in text]
    result = shell(tmp_path, f"run_installed() {{ printf '%s' \"$1\"; }}\nSPACEWORKS_ACCEPT_CHANGES='{given}'\n{line.strip()}\n")
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith(f"SPACEWORKS_ACCEPT_CHANGES='{passed_on}' "), result.stdout

"""Both recovery entry points resolve to the verified, protected release."""

import hashlib
import os
from pathlib import Path
import runpy
import subprocess
import tarfile
from tempfile import TemporaryDirectory

import pytest


ROOT = Path(__file__).resolve().parents[3]
TOOL = ROOT / "scripts/installer/recovery-toolchain.py"
RELEASE = "1.0.0-main.42.aaaaaaaaaaaa"
pytestmark = pytest.mark.skipif(
    not (ROOT / "scripts/restore.sh").is_file()
    or getattr(os, "geteuid", lambda: -1)() != 0 or not Path("/root").is_dir(),
    reason="Requires the host scripts and a root Linux test process.",
)


def test_restore_and_import_use_the_verified_code_for_a_nonroot_install():
    api = runpy.run_path(str(TOOL))
    with TemporaryDirectory(dir="/root") as folder:
        root = Path(folder)
        code = root / "protected"
        deployment = root / "user-install"
        deployment.mkdir(0o700)
        os.chown(deployment, 65534, 65534)
        marker = deployment / ".spaceworks-version"
        marker.write_text(RELEASE, encoding="utf-8")
        user_scripts = deployment / "scripts"
        user_scripts.mkdir()
        for entry in ("restore.sh", "import-backup.sh"):
            script = user_scripts / entry
            script.write_text("exit 99\n", encoding="utf-8")
            os.chown(script, 65534, 65534)
        bundle = root / "release.tar.gz"
        with tarfile.open(bundle, "w:gz") as archive:
            for path in sorted(api["FILES"]):
                archive.add(ROOT / path, arcname=f"release/{path}", recursive=False)

        with pytest.raises(ValueError, match="differs from the verified release"):
            api["install"](code, deployment, RELEASE, bundle, "0" * 64, "SpaceWorks-Labs/SpaceWorks")
        digest = hashlib.sha256(bundle.read_bytes()).hexdigest()
        api["install"](code, deployment, RELEASE, bundle, digest, "SpaceWorks-Labs/SpaceWorks")
        for operation, entry in api["COMMANDS"].items():
            command, env = api["recovery_command"](code, operation, deployment, [])
            selected = Path(command[1])
            assert selected == api["generation"](code, deployment, RELEASE) / "scripts" / entry
            assert selected.stat().st_uid == 0 and selected.stat().st_mode & 0o022 == 0
            assert env["SPACEWORKS_UPDATE_INSTALL_DIR"] == str(deployment)
            assert env["MAKERSPACE_IMAGE_TAG"] == RELEASE
            # The protected entry authenticates its helpers and then reaches normal argument validation.
            completed = subprocess.run(command, env=env, capture_output=True, text=True, check=False, timeout=10)
            if operation == "retention":  # takes no arguments; it stops at the missing settings instead
                assert "protected" not in completed.stderr and str(user_scripts) not in completed.stderr
                continue
            assert completed.returncode == 1
            assert f"Usage: scripts/{entry}" in completed.stderr

        helper = api["generation"](code, deployment, RELEASE) / "scripts/installer/restore-owner.sh"
        helper.chmod(0o666)
        with pytest.raises(ValueError, match="protected root-owned paths"):
            api["recovery_command"](code, "restore", deployment, [])


def test_current_recovery_launcher_accepts_a_protected_pre_scanner_generation():
    api = runpy.run_path(str(TOOL))
    with TemporaryDirectory(dir="/root") as directory:
        base = Path(directory) / "recovery"
        root = Path(directory) / "install"
        root.mkdir()
        generation = api["generation"](base, root, RELEASE)
        for relative in api["FILES"] - {api["SCANNER_LAYER"]} - set(api["LATER_FILES"]):
            target = generation / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("# verified previous release\n", encoding="utf-8")
        (generation / "coordinates.json").write_text(
            '{"MAKERSPACE_IMAGE_TAG": "' + RELEASE + '"}', encoding="utf-8"
        )

        selected, _ = api["verified_generation"](base, root, RELEASE)
        assert selected == generation
        with pytest.raises(FileNotFoundError):  # an older release has no protected retention entry yet
            (root / ".spaceworks-version").write_text(RELEASE, encoding="utf-8")
            api["recovery_command"](base, "retention", root, [])
        own_copy = generation / "scripts/installer/recovery-toolchain.py"
        for relative, name in api["LATER_FILES"].items():
            own_copy.write_text(f'FILES = {{"{name}"}}\n', encoding="utf-8")
            with pytest.raises(FileNotFoundError, match=name.replace(".", r"\.")):
                api["verified_generation"](base, root, RELEASE)
        own_copy.write_text("# verified previous release\n", encoding="utf-8")

        (generation / "scripts/compose-deployment.sh").write_text(
            "CONFIG_FILE=docker-compose.scanner.yml\n", encoding="utf-8"
        )
        with pytest.raises(FileNotFoundError, match=r"docker-compose\.scanner\.yml"):
            api["verified_generation"](base, root, RELEASE)

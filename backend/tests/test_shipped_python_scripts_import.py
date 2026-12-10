"""Every shipped Python script's module scope must execute without raising.

`scripts/validate-compose-wrapper.py` shipped with `ROOT = Path(...)` at module scope and
no `from pathlib import Path`, so it raised `NameError` before parsing a single argument.
`scripts/spaceworks-compose.sh` runs it (`set -euo pipefail`, then `"${VALIDATE[@]}"`)
BEFORE `exec docker compose`, so that one missing import aborted every compose command on
every topology - setup, update, restore and backup import alike. Nothing caught it because
no test executed the file: the wrapper is shell, and the suite only ever imported the
Django code these scripts call into.

The instrument is `exec_module`, not `--help`. Running module scope is exactly the failure
class - a missing import, a typo'd constant, a bad `sys.path` edit - while `main()` stays
behind its `__main__` guard, so scripts with different CLI conventions are not held to
argparse's exit codes. `bundled-database-url.py` takes a bare file path and would fail a
`--help` probe for reasons that say nothing about the module.

Subprocess rather than in-process import: these scripts insert `backend/` on `sys.path` and
import Django modules at module scope, and doing that inside the test session would leak
across tests.
"""

import os
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(
    not (ROOT / "install.sh").exists(),
    reason="host-only: the repository root is not in the backend image",
)

_EXEC_MODULE_SCOPE = """
import importlib.util
import sys
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1]).parent))

spec = importlib.util.spec_from_file_location("shipped_script_under_test", sys.argv[1])
try:
    spec.loader.exec_module(importlib.util.module_from_spec(spec))
except SystemExit as stop:
    # A script that reads its first argument at module scope refuses the script path it is handed
    # here; reaching that refusal proves every import above it (Django setup included) ran.
    if str(stop.code) != sys.argv[2]:
        raise
"""

# Scripts the host pipes into the backend container, where backend/ is the working directory.
# Module scope of external-db-dump.py ends by validating its dump-name argument.
_CONTAINER_SCRIPT_REFUSALS = {"external-db-dump.py": "Invalid dump name."}


def _shipped_python_scripts():
    return sorted([*ROOT.glob("scripts/*.py"), *ROOT.glob("scripts/installer/*.py")])


def test_the_scan_finds_the_shipped_python_scripts():
    """A glob that matched nothing would make every test below vacuously pass."""
    found = {path.name for path in _shipped_python_scripts()}
    assert "validate-compose-wrapper.py" in found, found
    assert len(found) >= 5, found


def _probe_capsule_members():
    """The runtime probes ship only inside probe-bundle.py's capsule, renamed to modules."""
    import ast

    tree = ast.parse((ROOT / "scripts/installer/probe-bundle.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == "FILES":
            return frozenset(ast.literal_eval(node.value))
    raise AssertionError("probe-bundle.py no longer declares FILES")


def _as_shipped(script, tmp_path):
    """Run a capsule member from the capsule layout it actually ships in (a13352cd)."""
    if script.parent.name != "installer" or script.name not in _probe_capsule_members():
        return script
    for name in _probe_capsule_members():
        source = (script.parent / name).read_text(encoding="utf-8")
        (tmp_path / name.replace("-", "_")).write_text(source, encoding="utf-8")
    return tmp_path / script.name.replace("-", "_")


def test_probe_capsule_members_are_shipped_scripts():
    found = {path.name for path in _shipped_python_scripts()}
    assert _probe_capsule_members() <= found


@pytest.mark.parametrize("script", _shipped_python_scripts(), ids=lambda path: path.name)
def test_shipped_python_script_module_scope_executes(script, tmp_path):
    script = _as_shipped(script, tmp_path)
    completed = subprocess.run(
        [sys.executable, "-c", _EXEC_MODULE_SCOPE, str(script), _CONTAINER_SCRIPT_REFUSALS.get(script.name, "")],
        env={**os.environ, "PYTHONPATH": os.pathsep.join(
            [str(ROOT / "backend"), *filter(None, [os.environ.get("PYTHONPATH")])])},
        capture_output=True,
        text=True,
        timeout=60,
        cwd=str(ROOT),
    )
    assert completed.returncode == 0, (
        f"{script.name} raised while executing module scope:\n"
        f"{completed.stdout}{completed.stderr}"
    )


# Model Docker's /app bind-free image filesystem without putting it on PYTHONPATH.
_IMAGE_MOUNT = """
import sys

class ImagePath(list):
    def insert(self, index, path):
        super().insert(index, sys.argv[3] if path == "/app" else path)

sys.path = ImagePath(sys.path)
"""


@pytest.mark.parametrize(("mount", "name"), [
    ("repo", "configure-compose-wrapper.py"),
    ("repo", "host-capability.py"),
    ("validation-code", "validate-compose-wrapper.py"),
])
def test_bundled_script_imports_backend_from_image(tmp_path, mount, name):
    script = tmp_path / mount / "scripts" / name
    script.parent.mkdir(parents=True)
    script.write_bytes((ROOT / "scripts" / name).read_bytes())
    completed = subprocess.run(
        [sys.executable, "-P", "-B", "-c", _IMAGE_MOUNT + _EXEC_MODULE_SCOPE,
         str(script), "", str(ROOT / "backend")],
        env={key: value for key, value in os.environ.items() if key != "PYTHONPATH"},
        cwd=ROOT / "backend",
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert completed.returncode == 0, completed.stderr



def test_cloud_host_initialization_requires_source_checkout(tmp_path, monkeypatch, capsys):
    import json
    import runpy

    script = tmp_path / "scripts/init-cloud-environment.py"
    script.parent.mkdir()
    script.write_bytes((ROOT / "scripts" / script.name).read_bytes())
    monkeypatch.setattr(os, "geteuid", lambda: 0, raising=False)
    run = runpy.run_path(str(script))["main"]
    ops_dir = tmp_path / "ops"
    assert run(["init-from-current-environment", "--run-id", "test", "--artifact-sha256", "a" * 64,
                "--ops-dir", str(ops_dir)]) == 78
    report = json.loads(capsys.readouterr().err)
    assert (report["status"], report["code"]) == ("failed", "host_source_checkout_required")
    assert not ops_dir.exists()

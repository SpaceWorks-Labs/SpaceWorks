"""A first update runs new updater scripts next to the installed release.

What runs in the installed (0.9.x) image may import only what that image has. What needs newer
packages runs in the selected release's image.
"""
import ast
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / "scripts"
TAGS = ("v0.9.3-main.29.c1f9518a5eed", "v0.9.2-main.27.913df57c490a")
# Sent into the installed release's container or image by the updater or the manual way back.
OLD_IMAGE = (
    "installer/rollback-state.py", "installer/rollback_watermarks.py", "installer/key-backfill-probe.py",
    "installer/capacity-metrics.py", "installer/retention.py", "installer/retention-receipts.py",
    "installer/legacy-identity.py", "restore-database-identity.py", "select-main-release.py",
    "installer/record-snapshot.py", "installer/update-rollback-record.py", "validate-compose-wrapper.py",
)
# In a container of the image of the release that the script belongs to.
OWN_IMAGE = {
    "bundled-database-url.py", "compose-capabilities.py", "configure-compose-wrapper.py", "host-capability.py",
    "probe-external.py", "recovery-toolchain.py", "restore-terminal.py", "update-restore-external.py",
    "verify-archive-dump.py",
}
# Run by the server's own Python, or only named in a file list.
HOST = {
    "__init__.py", "affected_tests.py", "answers.py", "bootstrap.py", "capacity.py", "cli.py", "completion.py",
    "compose-plugin.py", "credential.py", "database_probe.py", "email_config.py", "environment.py", "errors.py",
    "external-db-dump.py", "external-restore-db.py", "free_profile.py", "host_commit.py", "import-journal.py",
    "init-cloud-environment.py", "interactive.py", "key-format.py", "kubernetes.py", "managed-files.py",
    "merge-continuity.py", "mutate.py", "native.py", "private_files.py", "probe-bundle.py", "probe-common.py",
    "probe-integrations.py", "probe-services.py", "probe-storage.py", "project-name.py", "recipes.py",
    "release-fetch.py", "release-host-bundle.py", "render.py", "retention-schedule.py", "root-files.py",
    "runner-release.py", "runtime-probes.py", "secret_files.py", "secrets.py", "service_probes.py", "state.py",
    "storage_probe.py", "uninstall-admission.py", "uninstall-files.py", "validation.py", "work-path.py",
}
# What those scripts take from the application; checked against both tags below.
OLD_APPLICATION = {
    "apps.audit.models": {"AuditLog"},
    "apps.audit.services": {"record"},
    "apps.backup.host_marker": {"MarkerState", "read_marker"},
    "apps.backup.host_pointer": {"PointerError"},
    "apps.backup.host_topology_record": {"TopologyRecordError", "validate_compose_wrapper"},
    "apps.backup.models": {"RestoreOperation"},
    "apps.encryption.models": {"MakerspaceEncryptionKey", "SearchKeyGeneration"},
    "apps.evidence.storage": {"_client"},
}
THIRD_PARTY = {"boto3", "botocore", "django", "psycopg2", "rest_framework_simplejwt"}


class Imports(ast.NodeVisitor):
    def __init__(self):
        self.found = set()

    def visit_Try(self, node):
        # An import the script itself survives without.
        if any(isinstance(h.type, ast.Name) and h.type.id == "ImportError" for h in node.handlers):
            for item in node.handlers + node.orelse + node.finalbody:
                self.visit(item)
        else:
            self.generic_visit(node)

    def visit_FunctionDef(self, node):
        # Only the selected image dumps, and only it arms (arm -> registered_tables).
        if node.name not in {"dump_with_snapshot", "registered_tables"}:
            self.generic_visit(node)

    def visit_If(self, node):
        # rollback-state.py: these actions run in the selected image, before Django is loaded.
        if ast.unparse(node.test).startswith("action in {'backup'"):
            return
        self.generic_visit(node)

    def visit_Import(self, node):
        self.found.update((alias.name, None) for alias in node.names)

    def visit_ImportFrom(self, node):
        self.found.update((node.module, alias.name) for alias in node.names)


def imports(name):
    visitor = Imports()
    visitor.visit(ast.parse((SCRIPTS / name).read_text(encoding="utf-8")))
    return visitor.found


def test_every_script_the_shell_names_has_a_known_place_to_run():
    existing = {path.name for path in SCRIPTS.rglob("*.py") if not {"ci", "dev"} & set(path.parts)}
    named = set()
    for shell in SCRIPTS.rglob("*.sh"):
        if not {"ci", "dev"} & set(shell.relative_to(SCRIPTS).parts):
            named.update(re.findall(r"[A-Za-z0-9_-]+\.py\b", shell.read_text(encoding="utf-8")))
    known = {Path(item).name for item in OLD_IMAGE} | OWN_IMAGE | HOST
    unplaced = (named & existing) - known
    assert not unplaced, f"Say where these run, above; the installed release's image has old packages: {unplaced}"


@pytest.mark.parametrize("script", OLD_IMAGE)
def test_a_script_for_the_installed_image_imports_only_what_it_has(script):
    local = {Path(item).stem for item in OLD_IMAGE}
    for module, name in imports(script):
        root = module.split(".")[0]
        if root in sys.stdlib_module_names or root in THIRD_PARTY or root in local:
            continue
        assert name in OLD_APPLICATION.get(module, ()), f"{script}: {module}.{name} is not in 0.9.x"


@pytest.mark.parametrize("tag", TAGS)
def test_the_listed_names_are_in_the_old_release(tag):
    def show(path):
        return subprocess.run(["git", "show", f"{tag}:{path}"], cwd=ROOT, capture_output=True, text=True,
                              encoding="utf-8")

    if not shutil.which("git") or show("backend/manage.py").returncode:
        pytest.skip("The old release tag is not in this checkout.")
    for module, names in OLD_APPLICATION.items():
        base = "backend/" + module.replace(".", "/")
        source = show(base + ".py")
        if source.returncode:
            source = show(base + "/__init__.py")
        assert not source.returncode, module
        tree = ast.parse(source.stdout)
        defined = {node.name for node in tree.body if hasattr(node, "name")}
        defined |= {alias.asname or alias.name for node in tree.body if isinstance(node, ast.ImportFrom)
                    for alias in node.names}
        assert names <= defined, (module, names - defined)


def test_the_pre_update_snapshot_runs_in_the_selected_image():
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("Requires bash.")
    program = r"""
set -euo pipefail
source scripts/installer/update-backup.sh
MAKERSPACE_BACKEND_IMAGE=registry/backend version=new current=old
release_revision() { echo commit; }
docker() { if [[ "$1" == image ]]; then echo commit; else echo "docker $*" >&2; fi; }
create_rollback_snapshot() { echo "snapshot tag=$MAKERSPACE_IMAGE_TAG check=$HOST_CONFIG_IMAGE $*"; }
pull_target_backend
snapshot_with_target_image name oid uuid
echo "after=${MAKERSPACE_IMAGE_TAG:-unset}"
"""
    env = {key: value for key, value in os.environ.items() if key != "MAKERSPACE_IMAGE_TAG"}
    done = subprocess.run([bash, "-c", program], cwd=ROOT, env=env, capture_output=True, text=True, check=True)
    assert done.stderr.splitlines() == ["docker pull registry/backend:new"]
    assert done.stdout.splitlines() == [
        "snapshot tag=new check=registry/backend:old name oid uuid",
        "after=unset",
    ]
    backup = (SCRIPTS / "installer/update-backup.sh").read_text(encoding="utf-8")
    body = backup[backup.index("create_update_backup() {"):].split("# Complete migrations")[0]
    assert "create_rollback_snapshot" not in body
    for function in body.split("create_external_update_backup() {"):
        # Both databases: the clear "could not download" refusal comes before the snapshot.
        assert 0 <= function.find("pull_target_backend") < function.find("snapshot_with_target_image")


def test_a_leftover_database_copy_is_removed_and_nothing_else(tmp_path):
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("Requires bash.")
    backups = tmp_path / "backups"
    backups.mkdir()
    kept = ("pre-update-1.sql.gz", "pre-update-1.sql.gz.state.json", ".rollback-dump.Abc123")
    for name in (*kept, ".rollback-backup.Abc123", ".rollback-state.Abc123"):
        (backups / name).write_text("x", encoding="utf-8")
    script = (SCRIPTS / "installer/update-backup.sh").as_posix()
    subprocess.run([bash, "-c", f'set -euo pipefail; source "{script}"; ROOT=. remove_stale_snapshot_files'],
                   cwd=tmp_path, check=True)
    assert sorted(path.name for path in backups.iterdir()) == sorted(kept)
    update = (SCRIPTS / "update.sh").read_text(encoding="utf-8")
    assert update.index("\nacquire_update_lock\n") < update.index("remove_stale_snapshot_files")


@pytest.mark.parametrize("label, accepted", [("a" * 40, True), ("b" * 40, False), ("", False)])
def test_the_pulled_image_must_carry_the_release_commit(label, accepted):
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("Requires bash.")
    program = f"""
set -euo pipefail
source scripts/installer/update-backup.sh
MAKERSPACE_BACKEND_IMAGE=registry/backend version=new current=old
die() {{ echo "refused: $*"; exit 3; }}
release_revision() {{ printf '%s\\n' {"a" * 40}; }}
docker() {{ [[ "$1" != image ]] || printf '%s\\n' '{label}'; }}
pull_target_backend
echo accepted
"""
    done = subprocess.run([bash, "-c", program], cwd=ROOT, capture_output=True, text=True)
    assert (done.returncode == 0) is accepted, done.stdout + done.stderr


def test_a_refusal_names_the_step_and_the_exception_class_only():
    program = (
        "import runpy, sys; sys.path.insert(0, 'scripts/installer'); "
        "sys.argv = ['rollback-state.py', 'backup', 'secretname', '1', '', 'pre-update-x.sql.gz']; "
        "runpy.run_path('scripts/installer/rollback-state.py', run_name='__main__')"
    )
    env = {key: value for key, value in os.environ.items() if not key.startswith("SW_ROLLBACK_")}
    done = subprocess.run([sys.executable, "-c", program], cwd=ROOT, env=env, capture_output=True, text=True)
    assert done.returncode == 1
    assert done.stderr.strip() == (
        "rollback_state_unverified: Could not verify the database rollback state "
        "(step: read the owner settings; error: KeyError)."
    )

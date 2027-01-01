"""Run setup's startup and completion stages against local service seams."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[4]
BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(not BASH, reason="requires Bash")


def setup_completion(root, *, storage, proxy_enabled="1", overrides=""):
    # The setup stage sources these two probe boundaries. Leave real proxy
    # generation and the external storage qualification decision in place.
    installer = root / "scripts/installer"
    installer.mkdir(parents=True, exist_ok=True)
    (installer / "outside-checks.sh").write_text(
        'run_outside_checks() { test -s spaceworks-proxy.nginx.conf || return 70; echo outside; }\n', newline="\n",
    )
    (installer / "completion.sh").write_text(
        'verify_full_host_completion() { echo completion; test "$PROXY_ENABLED" = 1; }\n', newline="\n",
    )
    (root / ".env").write_text(
        f"SPACEWORKS_STORAGE={storage}\nBACKUP_AGE_RECIPIENT=test\nBACKUP_ARCHIVE_SIGNING_PRIVATE_KEY=test\n",
        newline="\n",
    )
    setup = (ROOT / "setup.sh").read_text(encoding="utf-8")
    stage = "checkpoint_install environment\n" + setup.split("checkpoint_install environment\n", 1)[1].split(
        "echo 'Email: set the mail server", 1
    )[0]
    script = '''set -euo pipefail
ROOT=$PWD
HTTPS_MODE=3
WEBHOST=api.example.org
STORAGE=$([[ "$TEST_STORAGE" == external ]] && echo 2 || echo 1)
BUILD_FROM_SOURCE=0
COMPOSE=(compose)
source "$REPO/scripts/compose-deployment.sh"
source "$REPO/scripts/cleanup-run-once.sh"
source "$REPO/scripts/setup-write-environment.sh"
source "$REPO/scripts/setup-proxy-config.sh"
die() { echo "$*" >&2; exit 1; }
say() { :; }
checkpoint_install() { :; }
prepare_compose_wrapper() { :; }
ensure_station_pepper() { :; }
ensure_restore_key() { echo made >> "$ROOT/restore-key-calls"; }
install_producer_capability() { :; }
compose() {
  case "$*" in
    pull) ;;
    'up -d') echo services-started ;;
    'exec -T backend python -c '*) echo readiness >&3 ;;
    'run --rm --no-deps -T backend --role management python manage.py verify_storage') echo qualified ;;
    *) return 99 ;;
  esac
}
exec 3>&1
'''
    return subprocess.run(
        [BASH, "-c", script + overrides + stage], cwd=root, text=True, capture_output=True, timeout=20,
        env={**os.environ, "REPO": ROOT.as_posix(), "TEST_STORAGE": storage,
             "FIRST_RUN": "1", "PROXY_ENABLED": proxy_enabled, "MAKERSPACE_IMAGE_TAG": "1.0.0-main.1.aaaaaaaaaaaa"},
    )


@pytest.mark.parametrize("published", [False, True])
def test_setup_writes_proxy_before_probes_and_can_retry_after_enabling_it(tmp_path, published):
    if published:
        (tmp_path / ".spaceworks-install.json").touch()
    first = setup_completion(tmp_path, storage="bundled", proxy_enabled="0")
    assert first.returncode == 1, first.stdout
    assert first.stderr.strip() == "Required full-host runtime checks failed."
    config = tmp_path / "spaceworks-proxy.nginx.conf"
    nginx = config.read_text()
    assert "server_name api.example.org;" in nginx
    assert "server_name files.api.example.org;" in nginx
    assert "proxy_pass http://127.0.0.1:9000;" in nginx
    assert first.stdout.index(config.name) < first.stdout.index("outside") < first.stdout.index("completion")
    instruction = ("--resume and SPACEWORKS_VERSION=1.0.0-main.1.aaaaaaaaaaaa" if published
                   else "rerun the same setup command")
    assert instruction in first.stdout

    assert (tmp_path / "restore-key-calls").read_text().split() == ["made"]

    retry = setup_completion(tmp_path, storage="bundled")
    assert retry.returncode == 0, retry.stderr
    assert retry.stdout.splitlines()[-4:] == ["outside", "services-started", "readiness", "completion"]


@pytest.mark.parametrize(("storage", "qualifies"), [("external", True), ("bundled", False)])
def test_first_setup_qualifies_only_external_storage_after_migrations_before_completion(tmp_path, storage, qualifies):
    result = setup_completion(tmp_path, storage=storage)
    assert result.returncode == 0, result.stderr
    events = ["outside", "services-started", "readiness"]
    if qualifies:
        events.append("qualified")
    events.append("completion")
    assert result.stdout.splitlines()[-len(events):] == events


def test_a_failed_image_download_leaves_an_install_that_resumes(tmp_path):
    """--resume validates the journal; the restore key is written after the first checkpoint."""
    release, repository = "1.0.0-main.1.aaaaaaaaaaaa", "SpaceWorks-Labs/SpaceWorks"
    state = [sys.executable, str(ROOT / "scripts/installer/state.py")]
    identity = ["--root", str(tmp_path), "--repository", repository, "--release", release]
    (tmp_path / ".spaceworks-release.json").write_text(json.dumps({
        "schema_version": 1, "repository": repository, "release": release, "commit": "a" * 40, "archive_sha256": "c" * 64}))
    subprocess.run([*state, "create", *identity], check=True, timeout=30)
    result = setup_completion(tmp_path, storage="bundled", overrides=f'''
python3 "$REPO/scripts/installer/private_files.py" secure .env
checkpoint_install() {{
  python3 "$REPO/scripts/installer/state.py" phase --root "$TEST_ROOT" --repository {repository} --release {release} --phase "$1"
}}
ensure_restore_key() {{ env_file_update .env TENANT_MIGRATION_AGE_RECIPIENT=age1test; }}
compose() {{ [[ "$*" != pull ]] || {{ echo 'download failed' >&2; return 18; }}; }}
'''.replace("$TEST_ROOT", str(tmp_path).replace("\\", "/")))
    assert result.returncode == 18 and "download failed" in result.stderr, result.stderr
    assert "TENANT_MIGRATION_AGE_RECIPIENT" in (tmp_path / ".env").read_text()
    if os.name == "nt":  # A rewrite there takes the folder's access list; Linux keeps the mode.
        subprocess.run([sys.executable, str(ROOT / "scripts/installer/private_files.py"), "secure", str(tmp_path / ".env")], check=True)
    resumed = subprocess.run([*state, "validate", *identity], capture_output=True, text=True, timeout=30)
    assert resumed.returncode == 0, resumed.stderr


@pytest.mark.parametrize("state, explained", [("137 true", True), ("1 false", False)])
def test_setup_says_when_the_database_setup_ran_out_of_memory(tmp_path, state, explained):
    fails = f"""compose() {{ case "$*" in pull) ;; 'ps -a -q migrate') echo container ;; *) return 1 ;; esac; }}
docker() {{ echo '{state}'; }}
"""
    result = setup_completion(tmp_path, storage="bundled", overrides=fails)
    assert result.returncode == 1, result.stderr
    assert ("SPACEWORKS_MIGRATION_MEM_LIMIT=" in result.stderr) == explained
    assert "The app did not start" in result.stderr

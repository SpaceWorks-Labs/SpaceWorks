import http.client
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tomllib

import pytest


ROOT = Path(__file__).resolve().parents[3]
SHELL = ROOT / "scripts/installer/update-backup.sh"
REVISION = "a" * 40
VERSION = f"1.0.0-main.42.{REVISION[:12]}"

pytestmark = pytest.mark.skipif(not SHELL.is_file(), reason="requires the host source checkout")


@pytest.mark.parametrize("status", [200, 201, 204, 301, 302, 401, 503, None])
def test_d5_private_readiness_probe_uses_only_status(monkeypatch, capsys, status):
    probe = re.search(r"^backend_ready_probe='\n(.*?)^'$", SHELL.read_text(encoding="utf-8"), re.M | re.S)[1]
    calls = []

    class FakeConnection:
        def __init__(self, host, port, timeout):
            assert (host, port, timeout) == ("localhost", 8000, 3)

        def request(self, method, path):
            assert (method, path) == ("GET", "/api/v1/health/readiness/")
            calls.append("request")

        def getresponse(self):
            if status is None:
                raise TimeoutError("private provider error")
            return type("Response", (), {"status": status})()

        def close(self):
            calls.append("close")

    monkeypatch.setattr(http.client, "HTTPConnection", FakeConnection)
    with pytest.raises(SystemExit) as exit_info:
        exec(compile(probe, "<private readiness probe>", "exec"), {})
    assert exit_info.value.code == (0 if status == 200 else 1)
    assert calls == ["request", "close"]
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize(("scenario", "exit_code", "attempts"), [
    ("ready", 0, 1), ("wrong_revision", 1, 0), ("replaced", 1, 1),
    ("unhealthy", 1, 12), ("slow_ready", 0, 3), ("marker_changed", 1, 1),
    ("marker_missing", 1, 0), ("initial_marker_wrong", 1, 0),
    ("checkout_after_staging_cleanup", 0, 2),
])
def test_d6_d7_d8_release_proof_binds_label_readiness_and_installed_marker(tmp_path, scenario, exit_code, attempts):
    bash = shutil.which("bash")
    if not bash or not shutil.which("python3"):
        pytest.skip("The host verification requires Bash and Python 3.")
    marker = tmp_path / ".spaceworks-version"
    if scenario != "marker_missing":
        marker.write_text(("1.0.0" if scenario == "initial_marker_wrong" else VERSION) + "\n", encoding="utf-8")
    checkout = scenario == "checkout_after_staging_cleanup"
    metadata = tmp_path / ".spaceworks-managed-files.json"
    if checkout:
        (tmp_path / ".git").mkdir()
        (tmp_path / "stage/runtime").mkdir(parents=True)
        metadata = tmp_path / "stage/runtime/.spaceworks-release.json"
    metadata.write_text(
        json.dumps({"release": VERSION, "commit": REVISION}), encoding="utf-8",
    )
    script = """
    set -euo pipefail
    source "$1"
    ROOT="$2" UPDATE_SCRIPT_DIR="$2/scripts" VERSION_FILE="$2/.spaceworks-version"
    APP_SERVICE=backend
    COMPOSE=(fake_compose)
    scenario="$3" expected="$4" count=0
    printf -v first '%064d' 1
    printf -v second '%064d' 2
    fake_compose() {
      [[ "$*" == 'ps --quiet backend' ]] || return 7
      if [[ "$scenario" == replaced && -e "$ROOT/probes" ]]; then printf '%s\n' "$second"
      else printf '%s\n' "$first"; fi
    }
    timeout() {
      [[ "$1" == -k && "$2" == 2s && "$3" =~ ^(8|10)s$ ]] || return 8
      shift 3
      "$@"
    }
    sleep() { :; }
    docker() {
      if [[ "$1" == inspect ]]; then
        if [[ "$scenario" == wrong_revision ]]; then printf '%040d\n' 3
        else printf '%s\n' "$expected"; fi
      elif [[ "$1" == exec && "$2" == "$first" ]]; then
        count=$((count + 1))
        printf '%s\n' probe >> "$ROOT/probes"
        if [[ "$scenario" == marker_changed ]]; then printf '%s\n' changed > "$VERSION_FILE"; fi
        if [[ "$scenario" == unhealthy || ( "$scenario" == slow_ready && "$count" -lt 3 ) ]]; then
          return 1
        fi
      else
        return 9
      fi
    }
    if [[ "$scenario" == checkout_after_staging_cleanup ]]; then
      BUNDLE_STAGE="$ROOT/stage"
      verify_running_release "$5"
      persist_verified_release "$5"
      mv "$BUNDLE_STAGE" "$ROOT/stage-removed"
      BUNDLE_STAGE=
      [[ ! -e "$ROOT/.spaceworks-managed-files.json" && "$(release_revision "$5")" == "$4" ]]
    fi
    verify_running_release "$5" 12 installed
    """
    result = subprocess.run(
        [bash, "-c", script, "verify-release", str(SHELL), str(tmp_path), scenario, REVISION, VERSION],
        capture_output=True, text=True, timeout=15,
    )
    probes = tmp_path / "probes"
    assert result.returncode == exit_code
    assert (probes.read_text().count("probe") if probes.exists() else 0) == attempts
    if checkout:
        assert json.loads((tmp_path / ".spaceworks-deployed-release.json").read_text()) == {
            "release": VERSION, "commit": REVISION,
        }


@pytest.mark.parametrize(("netlify_revision", "build_revision", "expected"), [
    (REVISION, None, REVISION), (None, REVISION, REVISION), (None, None, None),
    (REVISION, "b" * 40, "error"), (REVISION + "\n", None, "error"),
])
def test_d9_stamp_validates_revision_configuration(tmp_path, netlify_revision, build_revision, expected):
    node = shutil.which("node")
    if node is None:
        pytest.skip("The frontend metadata writer requires Node.")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "dist").mkdir()
    script = tmp_path / "scripts/write-build-revision.mjs"
    shutil.copyfile(ROOT / "frontend/scripts/write-build-revision.mjs", script)
    env = {key: value for key, value in os.environ.items() if key not in {"COMMIT_REF", "SPACEWORKS_BUILD_REVISION"}}
    if netlify_revision is not None:
        env["COMMIT_REF"] = netlify_revision
    if build_revision is not None:
        env["SPACEWORKS_BUILD_REVISION"] = build_revision
    target = tmp_path / "dist/.well-known/spaceworks-deployment.json"
    result = subprocess.run([node, str(script)], cwd=ROOT, env=env, capture_output=True, timeout=15)
    if expected == "error":
        assert result.returncode == 1 and not target.exists()
    else:
        assert result.returncode == 0
        assert json.loads(target.read_text(encoding="utf-8")) == {"revision": expected}
        assert not (tmp_path / "dist/deployment.json").exists()
        repeated = subprocess.run([node, str(script)], cwd=ROOT, env=env, capture_output=True, timeout=15)
        assert repeated.returncode == 1
        assert json.loads(target.read_text(encoding="utf-8")) == {"revision": expected}


def test_d10_netlify_stamp_follows_build_and_is_uncached():
    package = json.loads((ROOT / "frontend/package.json").read_text(encoding="utf-8"))
    assert package["scripts"]["build"].endswith("npm run build:bundle && node scripts/write-build-revision.mjs")
    assert package["scripts"]["build:bundle"].startswith("vite build &&")
    config = tomllib.loads((ROOT / "netlify.toml").read_text(encoding="utf-8"))
    assert config["build"]["command"] == "npm run build"
    headers = (ROOT / "frontend/public/_headers").read_text(encoding="utf-8")
    assert "/.well-known/spaceworks-deployment.json\n  Cache-Control: no-store" in headers
    nginx = (ROOT / "frontend/nginx.conf").read_text(encoding="utf-8")
    assert "location = /.well-known/spaceworks-deployment.json {" in nginx
    assert "location = /deployment.json {" not in nginx

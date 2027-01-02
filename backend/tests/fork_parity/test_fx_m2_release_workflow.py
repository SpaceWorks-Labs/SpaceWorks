import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
REVISION = "a" * 40
OTHER_REVISION = "b" * 40
VERSION = f"1.0.0-main.42.{REVISION[:12]}"
CONTAINER = "c" * 64


@pytest.fixture
def jobs():
    workflow = ROOT / ".github/workflows/release.yml"
    return yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"]


def test_hosted_frontend_checks_the_published_sha_independently(jobs):
    frontend = jobs["frontend"]
    assert set(frontend["needs"]) == {"prepare", "promote-latest"}
    assert frontend["runs-on"] == "ubuntu-latest"
    assert frontend["permissions"] == {"contents": "read"}
    assert frontend["if"] == (
        "github.ref == 'refs/heads/main' && vars.PRODUCTION_FRONTEND_URL != '' "
        "&& needs.promote-latest.outputs.eligible == 'true'"
    )
    assert jobs["prepare"]["outputs"]["revision"] == "${{ github.sha }}"
    checkout, checker = frontend["steps"]
    assert re.fullmatch(r"actions/checkout@[0-9a-f]{40}", checkout["uses"])
    assert checkout["with"] == {
        "ref": "${{ needs.prepare.outputs.revision }}",
        "persist-credentials": False,
    }
    assert checker["env"] == {
        "EXPECTED_SHA": checkout["with"]["ref"],
        "PRODUCTION_FRONTEND_URL": "${{ vars.PRODUCTION_FRONTEND_URL }}",
    }
    assert checker["run"] == (
        'python3 scripts/check-frontend-deployment.py --expected-revision "$EXPECTED_SHA" '
        '--url "$PRODUCTION_FRONTEND_URL"'
    )


def _shell_stub(path, body):
    path.write_text("#!/usr/bin/env bash\nset -euo pipefail\n" + body, encoding="utf-8")
    path.chmod(0o755)


@pytest.mark.skipif(
    os.name == "nt" or not shutil.which("bash") or not shutil.which("timeout"),
    reason="The release server uses Bash and GNU timeout",
)
@pytest.mark.parametrize(
    "head,image,exit_code,commands",
    [
        (REVISION, REVISION, 0, ["update", "inspect", "exec", "inspect"]),
        (REVISION, OTHER_REVISION, 1, ["update", "inspect"]),
        (OTHER_REVISION, REVISION, 0, []),
    ],
    ids=["verified", "wrong-image", "superseded"],
)
def test_release_step_reports_proof_only_after_installed_verification(
    jobs, tmp_path, head, image, exit_code, commands,
):
    deploy = jobs["deploy"]
    step, = deploy["steps"]
    assert step["id"] == "deploy"
    assert deploy["outputs"]["verified"] == "${{ steps.deploy.outputs.verified }}"
    scripts = tmp_path / "scripts"
    (scripts / "installer").mkdir(parents=True)
    shutil.copyfile(
        ROOT / "scripts/installer/update-backup.sh",
        scripts / "installer/update-backup.sh",
    )
    (tmp_path / ".spaceworks-version").write_text(VERSION + "\n", encoding="utf-8")
    (tmp_path / ".spaceworks-release.json").write_text(
        json.dumps({"release": VERSION, "commit": REVISION}), encoding="utf-8",
    )
    command_log = tmp_path / "commands"
    command_log.touch()
    output = tmp_path / "output"
    output.touch()
    _shell_stub(scripts / "update.sh", '[[ "$*" == "--force --no-module-changes --version $VERSION" ]]\necho update >> "$COMMAND_LOG"\n')
    _shell_stub(scripts / "curl", 'printf \'{"sha":"%s"}\\n\' "$HEAD_REVISION"\n')
    _shell_stub(
        scripts / "spaceworks-compose.sh",
        '[[ "$*" == "bundled ps --quiet backend" ]]\necho "$CONTAINER_ID"\n',
    )
    _shell_stub(
        scripts / "docker",
        'echo "$1" >> "$COMMAND_LOG"\n'
        'case "$1" in\n'
        '  inspect) [[ "${!#}" == "$CONTAINER_ID" ]]; echo "$IMAGE_REVISION" ;;\n'
        '  exec) [[ "$2" == "$CONTAINER_ID" && "$5" == *"/api/v1/health/readiness/"* ]] ;;\n'
        '  *) exit 1 ;;\n'
        'esac\n',
    )
    result = subprocess.run(
        ["bash", "-c", step["run"]],
        env={
            **os.environ,
            "PATH": f"{scripts}{os.pathsep}{os.environ['PATH']}",
            "SPACEWORKS_DIR": str(tmp_path),
            "GITHUB_REPOSITORY": "example/spaceworks",
            "GITHUB_SHA": REVISION,
            "GITHUB_OUTPUT": str(output),
            "VERSION": VERSION,
            "HEAD_REVISION": head,
            "IMAGE_REVISION": image,
            "CONTAINER_ID": CONTAINER,
            "COMMAND_LOG": str(command_log),
        },
        capture_output=True, text=True, timeout=10, check=False,
    )
    assert result.returncode == exit_code, (result.stdout, result.stderr)
    assert command_log.read_text(encoding="utf-8").splitlines() == commands
    assert output.read_text(encoding="utf-8") == ("verified=true\n" if "exec" in commands else "")
    if exit_code:
        assert "revision or private backend readiness could not be verified" in result.stdout


@pytest.mark.parametrize(
    "server_result,server_configured,server_verified,frontend_result,frontend_configured,expected",
    [
        ("success", True, True, "success", True, ("Verified", "Verified", "Verified", 0)),
        ("success", True, False, "success", True, ("Not verified", "Skipped / not verified", "Verified", 0)),
        ("skipped", False, False, "skipped", False, (
            "Not verified", "Not configured / not verified", "Not configured / not verified", 0,
        )),
        ("failure", True, True, "cancelled", True, ("Failed", "Failed", "Failed (cancelled)", 1)),
    ],
    ids=["verified", "superseded", "unconfigured", "failure-and-cancellation"],
)
def test_release_report_uses_actual_component_results(
    jobs, tmp_path, server_result, server_configured, server_verified,
    frontend_result, frontend_configured, expected,
):
    report = jobs["deployment-report"]
    assert report["if"] == "always() && github.ref == 'refs/heads/main'"
    assert report["needs"] == ["deploy", "frontend"]
    step = report["steps"][-1]
    assert step["env"]["SERVER_RESULT"] == "${{ needs.deploy.result }}"
    assert step["env"]["SERVER_VERIFIED"] == "${{ needs.deploy.outputs.verified }}"
    assert step["env"]["FRONTEND_RESULT"] == "${{ needs.frontend.result }}"
    python, script = step["run"].split()
    assert python == "python3"
    summary = tmp_path / "summary"
    result = subprocess.run(
        [sys.executable, str(ROOT / script)],
        env={
            **os.environ,
            "GITHUB_STEP_SUMMARY": str(summary),
            "SERVER_RESULT": server_result,
            "SERVER_CONFIGURED": str(server_configured).lower(),
            "SERVER_VERIFIED": str(server_verified).lower(),
            "FRONTEND_RESULT": frontend_result,
            "FRONTEND_CONFIGURED": str(frontend_configured).lower(),
        },
        capture_output=True, text=True, timeout=5, check=False,
    )
    overall, server, frontend, exit_code = expected
    assert result.returncode == exit_code, result.stderr
    assert summary.read_text(encoding="utf-8").splitlines() == [
        f"Deployment: {overall}", "",
        f"Production server: {server}", "",
        f"Hosted frontend: {frontend}",
    ]

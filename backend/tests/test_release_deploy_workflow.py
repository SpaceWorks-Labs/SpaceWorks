"""The only server runner job consumes a published version without checking out code."""
import os
from pathlib import Path
import re
import shutil
import subprocess

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
GITHUB = ROOT / ".github"
WORKFLOWS = GITHUB / "workflows"


def workflow_files():
    return sorted(path for path in WORKFLOWS.iterdir() if path.suffix in {".yml", ".yaml"})


def action_files():
    return sorted(path for path in GITHUB.rglob("action.*") if path.suffix in {".yml", ".yaml"})


def test_release_job_is_opt_in_main_only_and_waits_for_publication():
    workflow = yaml.safe_load((WORKFLOWS / "release.yml").read_text())
    deploy = workflow["jobs"]["deploy"]
    assert deploy["runs-on"] == ["self-hosted", "spaceworks-prod"]
    assert deploy["if"] == "github.ref == 'refs/heads/main' && vars.SPACEWORKS_DEPLOY == 'true' && needs.promote-latest.outputs.eligible == 'true'"
    assert set(deploy["needs"]) >= {"prepare", "publish", "github-release", "promote-latest"}
    assert deploy["environment"] == "production"
    assert deploy["permissions"] == {}
    assert deploy["timeout-minutes"] >= 60
    assert deploy["concurrency"] == {"group": "spaceworks-prod-deploy", "cancel-in-progress": False}
    assert len(deploy["steps"]) == 1
    for step in deploy["steps"]:
        assert "uses" not in step
        assert "${{" not in step["run"]
        assert step["env"]["VERSION"] == "${{ needs.prepare.outputs.version }}"
        assert 'bash "${SPACEWORKS_DIR:-/opt/spaceworks}/scripts/update.sh"' in step["run"]
        assert '--force --no-module-changes --version "$VERSION"' in step["run"]


def test_no_other_job_or_workflow_can_target_the_server_runner():
    for path in WORKFLOWS.iterdir():
        if path.suffix not in {".yml", ".yaml"}:
            continue
        document = yaml.safe_load(path.read_text())
        for name, job in document["jobs"].items():
            if path.name == "release.yml" and name == "deploy":
                continue
            assert "self-hosted" not in str(job)
            assert "spaceworks-prod" not in str(job)


def test_multiarchitecture_build_and_queued_deploy_rechecks_main():
    workflow = yaml.safe_load((WORKFLOWS / "release.yml").read_text())
    jobs = workflow["jobs"]
    assert jobs["build"]["strategy"]["matrix"]["arch"] == ["amd64", "arm64"]
    build = next(step for step in jobs["build"]["steps"] if step.get("id") == "build")
    assert build["with"]["platform"] == "linux/${{ matrix.arch }}"
    assert "push-by-digest=true" in build["with"]["outputs"]
    # The arm64 image is only run (verified) under emulation, never built that way.
    assert any(re.fullmatch(r"docker/setup-qemu-action@[0-9a-f]{40}", step.get("uses", ""))
               for step in jobs["publish"]["steps"])
    assert jobs["promote-latest"]["outputs"]["eligible"] == "${{ steps.head.outputs.current }}"
    deploy = jobs["deploy"]["steps"][0]["run"]
    assert deploy.index("/commits/main") < deploy.index("scripts/update.sh")
    assert '"${BASH_REMATCH[1]}" != "$GITHUB_SHA"' in deploy


@pytest.mark.skipif(not shutil.which("bash"), reason="requires Bash")
@pytest.mark.parametrize(("installed", "released", "deploys"), [
    ("0.9.3-main.41.a1b2c3d4e5f6", "1.0.0-main.90.aaaaaaaaaaaa", False),
    ("0.9.2", "1.1.0-main.95.aaaaaaaaaaaa", False),
    ("1.0.0-main.90.aaaaaaaaaaaa", "1.0.1-main.91.bbbbbbbbbbbb", True),
    ("0.11.0-main.7.aaaaaaaaaaaa", "1.0.0-main.90.aaaaaaaaaaaa", True),
    (None, "1.0.0-main.90.aaaaaaaaaaaa", True),
])
def test_a_0_9_server_is_skipped_with_the_command_to_run_and_later_ones_deploy(tmp_path, installed, released, deploys):
    """Decision 2247. Runs the job's own script against a made-up install folder; nothing real is contacted."""
    sha = "a" * 40
    install, fakes = tmp_path / "spaceworks", tmp_path / "bin"
    (install / "scripts").mkdir(parents=True)
    fakes.mkdir()
    if installed:
        (install / ".spaceworks-version").write_text(installed + "\n")
    (install / "scripts/update.sh").write_text('echo "updater $*"\nexit 7\n', newline="\n")
    (fakes / "curl").write_text(f"#!/bin/sh\necho '{{\"sha\": \"{sha}\"}}'\n", newline="\n")
    (fakes / "curl").chmod(0o755)
    script = yaml.safe_load((WORKFLOWS / "release.yml").read_text(encoding="utf-8"))["jobs"]["deploy"]["steps"][0]["run"]
    output = tmp_path / "output"
    output.touch()
    result = subprocess.run(
        [shutil.which("bash"), "-c", 'PATH="$PWD/bin:$PATH"\n' + script], cwd=tmp_path, capture_output=True, text=True,
        timeout=60, env={**os.environ, "SPACEWORKS_DIR": install.as_posix(), "VERSION": released, "GITHUB_SHA": sha,
                         "GITHUB_REPOSITORY": "Example/Fork", "GITHUB_OUTPUT": output.as_posix()})
    assert output.read_text() == ""  # never reported as verified
    if deploys:
        assert result.returncode == 7, result.stderr
        assert result.stdout == f"updater --force --no-module-changes --version {released}\n"
        return
    assert result.returncode == 0, result.stderr
    assert "updater" not in result.stdout
    assert f"This server runs {installed}." in result.stdout and "nothing was changed" in result.stdout
    assert "curl -fsSL https://raw.githubusercontent.com/Example/Fork/main/install.sh | bash" in result.stdout


def _uses_nodes(node):
    if isinstance(node, yaml.MappingNode):
        for key, value in node.value:
            if key.value == "uses":
                yield value
            else:
                yield from _uses_nodes(value)
    elif isinstance(node, yaml.SequenceNode):
        for item in node.value:
            yield from _uses_nodes(item)


def test_every_release_github_action_is_pinned_to_a_commit_sha():
    for path in workflow_files() + action_files():
        source = path.read_text(encoding="utf-8")
        lines = source.splitlines()
        for node in _uses_nodes(yaml.compose(source)):
            assert isinstance(node, yaml.ScalarNode), path
            uses = node.value
            if uses.startswith("./"):
                continue
            location = f"{path}:{node.start_mark.line + 1}: {uses}"
            assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", uses), location
            comment = lines[node.end_mark.line][node.end_mark.column:].strip()
            assert re.fullmatch(r"# v[0-9]+(?:\.[0-9]+)*", comment), location


def test_workflow_scripts_use_environment_values_and_checkout_keeps_no_token():
    for path in workflow_files() + action_files():
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        if "jobs" in document:
            jobs = [job for job in document["jobs"].values() if "steps" in job]
            for job in jobs:
                assert job["timeout-minutes"] > 0, path
        else:
            jobs = [document["runs"]]
        for job in jobs:
            for step in job.get("steps", []):
                assert "${{" not in step.get("run", ""), (path, step.get("name"))
                if step.get("uses", "").startswith("actions/checkout@"):
                    assert step["with"]["persist-credentials"] is False, path

    promotion = yaml.safe_load((GITHUB / "actions/promote-release/action.yml").read_text(encoding="utf-8"))
    verify = next(step for step in promotion["runs"]["steps"] if "verify-release-images.sh" in step.get("run", ""))
    assert verify["env"]["VERSION"] == "${{ inputs.version }}"
    assert verify["run"] == './scripts/verify-release-images.sh "$VERSION"'


def test_release_write_permissions_are_granted_only_where_used():
    workflow = yaml.safe_load((WORKFLOWS / "release.yml").read_text(encoding="utf-8"))
    assert workflow["permissions"] == {}
    assert {name: job["permissions"] for name, job in workflow["jobs"].items()} == {
        "prepare": {"contents": "read"},
        "build": {"contents": "read", "packages": "write"},
        "publish": {"contents": "read", "packages": "write"},
        "assets": {"contents": "read", "id-token": "write"},
        "github-release": {"contents": "write"},
        "promote-latest": {"contents": "write", "packages": "write"},
        "deploy": {},
        "frontend": {"contents": "read"},
        "deployment-report": {"contents": "read"},
    }


def test_dependabot_groups_weekly_github_actions_updates():
    document = yaml.safe_load((GITHUB / "dependabot.yml").read_text(encoding="utf-8"))
    assert document["version"] == 2
    update = next(row for row in document["updates"] if row["package-ecosystem"] == "github-actions")
    assert update["directory"] == "/" and update["schedule"]["interval"] == "weekly"
    assert update["groups"]["github-actions"]["patterns"] == ["*"]


def test_published_images_never_reuse_cached_os_package_layers():
    """A cached apt layer would publish the image without the distribution's security updates."""
    action = yaml.safe_load((GITHUB / "actions/build-release-image/action.yml").read_text(encoding="utf-8"))
    build = next(step for step in action["runs"]["steps"]
                 if step.get("uses", "").startswith("docker/build-push-action@"))
    uncached = set(build["with"].get("no-cache-filters", "").split(","))
    stages = re.split(r"(?m)^FROM ", (ROOT / "backend" / "Dockerfile").read_text())[1:]
    shipped = {stage.split("\n")[0].split()[-1]
               for stage in stages if "apt-get" in stage}
    # Build-only stages copy one verified file out, and `full` is never published.
    assert shipped - {"catalogues", "pgdg-key", "ffprobe-build", "full"} == {"application", "server-tools"}
    assert uncached >= {"application", "server-tools"}

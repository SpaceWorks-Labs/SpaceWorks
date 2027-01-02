"""Regression contracts for the installer and deployment audit fixes."""
import ast
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SH = shutil.which("sh") or shutil.which("bash")
CADDY_FILES = ("deploy/Caddyfile", "deploy/Caddyfile.saas", "deploy/Caddyfile.saas-install")
NGINX_FILES = ("frontend/nginx.conf", "deploy/nginx.api-only.conf")


def read(relative):
    return (ROOT / relative).read_text(encoding="utf-8")


def variables(relative, *names):
    source = ast.parse(read(relative))
    return {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in source.body
        if isinstance(node, ast.Assign)
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id in names
    }


def test_mutation_pipelines_fail_when_the_tool_before_tee_fails():
    jobs = yaml.safe_load(read(".github/workflows/mutation.yml"))["jobs"]
    pipelines = [
        step for job in jobs.values() for step in job["steps"]
        if "| tee" in step.get("run", "")
    ]
    assert len(pipelines) >= 2
    for step in pipelines:
        assert step.get("shell") == "bash" or re.search(r"^set -[a-z]+ pipefail$", step["run"], re.M)


@pytest.mark.skipif(SH is None or os.name == "nt", reason="requires POSIX sh and find")
def test_catalogue_compile_propagates_msgfmt_failure(tmp_path):
    locale = tmp_path / "catalogues"
    locale.mkdir()
    (locale / "broken.po").write_text("invalid catalogue\n", encoding="utf-8")
    msgfmt = tmp_path / "msgfmt"
    msgfmt.write_text("#!/bin/sh\nprintf 'invalid catalogue\\n' >&2\nexit 7\n", encoding="utf-8")
    msgfmt.chmod(0o755)
    command = next(line.removeprefix("RUN ") for line in read("backend/Dockerfile").splitlines()
                   if line.startswith("RUN find /src/locale"))
    result = subprocess.run(
        [SH, "-c", command.replace("/src/locale", "catalogues")],
        cwd=tmp_path, env={**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"},
        capture_output=True, text=True, timeout=10,
    )
    assert (result.returncode, result.stderr) == (1, "invalid catalogue\n")


def test_pr_concurrency_includes_head_repository_and_an_empty_part_cannot_run_everything():
    workflow = yaml.safe_load(read(".github/workflows/tests.yml"))
    assert workflow["concurrency"]["group"] == (
        "tests-${{ github.event.pull_request.head.repo.full_name || github.event.pull_request.number || github.repository }}:"
        "${{ github.head_ref || github.ref_name }}-${{ github.event_name }}"
    )
    # Every @file job writes its list through test_parts.py, which refuses an empty one (decision 1528).
    for job in workflow["jobs"].values():
        runs = [step.get("run", "") for step in job["steps"]]
        if any(" @.ci-" in run for run in runs):
            assert any("scripts/ci/test_parts.py write backend/.ci-" in run for run in runs)


def test_dependency_audit_uses_production_lockfile_and_weekly_grouped_updates():
    workflow = yaml.load(read(".github/workflows/security-audit.yml"), Loader=yaml.BaseLoader)
    for trigger in ("pull_request", "push"):
        assert "frontend/package-lock.json" in workflow["on"][trigger]["paths"]
        assert ".github/security-audit-allowlist.json" in workflow["on"][trigger]["paths"]
    assert workflow["on"]["schedule"]
    jobs = workflow["jobs"]
    pip_step = jobs["pip-audit"]["steps"][-1]["run"]
    assert "pip-audit --strict -r backend/requirements.txt" in pip_step
    npm_step = jobs["npm-audit"]["steps"][-1]
    assert npm_step["working-directory"] == "frontend"
    assert "npm audit --omit=dev --audit-level=high --json" in npm_step["run"]
    assert isinstance(json.loads(read(".github/security-audit-allowlist.json")), list)
    updates = {row["package-ecosystem"]: row for row in yaml.safe_load(read(".github/dependabot.yml"))["updates"]}
    for ecosystem in ("github-actions", "pip", "npm", "docker"):
        assert updates[ecosystem]["schedule"]["interval"] == "weekly"
        assert updates[ecosystem]["groups"]


def test_audit_exceptions_require_reason_and_expire(tmp_path):
    """Exercise the workflow's exception parser with local data only."""
    workflow = yaml.safe_load(read(".github/workflows/security-audit.yml"))
    step = next(step for step in workflow["jobs"]["pip-audit"]["steps"]
                if step.get("name") == "Validate advisory exceptions")
    code = step["run"].split("\n", 1)[1].rsplit("\nPY\n", 1)[0]
    (tmp_path / ".github").mkdir()
    allowlist = tmp_path / ".github/security-audit-allowlist.json"
    rows = [
        {"ecosystem": "pip", "id": "GHSA-expired", "reason": "previous exception", "expires": "2000-01-01"},
        {"ecosystem": "npm", "id": "12345", "reason": "reviewed exception", "expires": "2999-01-01"},
    ]

    def run():
        allowlist.write_text(json.dumps(rows), encoding="utf-8")
        return subprocess.run([sys.executable, "-c", code], cwd=tmp_path,
                              env={**os.environ, "RUNNER_TEMP": str(tmp_path)},
                              capture_output=True, text=True, timeout=10)

    result = run()
    assert result.returncode == 0, result.stderr
    active = json.loads((tmp_path / "spaceworks-accepted-advisories.json").read_text())
    assert active == {"pip": [], "npm": ["12345"]}
    rows[1]["reason"] = " "
    result = run()
    assert (result.returncode, result.stderr) == (1, "Invalid or duplicate dependency audit exception.\n")


def test_contributor_docs_describe_tests_and_immutable_release_tags():
    for filename in ("CONTRIBUTING.md", "DEVELOPMENT.md"):
        source = read(f".github/{filename}")
        assert "Tests workflow runs" in source
        assert "Actions does not run the test suite" not in source
        assert "Tests are local only" not in source
    development = read(".github/DEVELOPMENT.md")
    assert "\x60v0.5.1-main.42.a1b2c3d4e5f6\x60" in development
    assert "\x60SpaceWorks 0.5.1\x60" in development


def test_release_note_names_the_backup_the_guided_control_plane_apply_keeps():
    line = next(
        row for row in read("docs/release-1.0.0.md").splitlines()
        if "Installer option 6: control-plane web access" in row
    )
    assert "keeps `.env.before-control-plane`" not in line
    assert "`backups/`" in line
    assert "env-before-" in line
    assert "env-$1-" in read("scripts/installer/env-file.sh")
    assert "backup_env before" in read("scripts/apply-settings.sh")
    # line-install-01-r3 F1: a successful rollback prints no path; only a failed rollback names the copy.
    assert "names the copy in its message" not in line
    assert "if the rollback itself fails, the message names the copy" in line
    failed_rollback = re.search(
        r"if ! rollback_control_plane >&2; then\n(.*?)\n    fi\n", read("scripts/apply-settings.sh"), re.S)
    assert failed_rollback and "The previous settings are kept at" in failed_rollback.group(1)


def test_deployment_contract_migration_heads_match_dependency_graph():
    heads = json.loads(read("deploy/contracts/models.json"))["migration_heads"]
    actual = {}
    for app in heads:
        directory = ROOT / "backend/apps" / app / "migrations"
        migrations = {path.stem for path in directory.glob("[0-9]*.py")}
        parents = set()
        for migration in migrations:
            source = ast.parse((directory / (migration + ".py")).read_text(encoding="utf-8"))
            for node in ast.walk(source):
                if not isinstance(node, ast.Assign) or not any(
                    isinstance(target, ast.Name) and target.id == "dependencies" for target in node.targets
                ):
                    continue
                for dependency in node.value.elts:
                    if isinstance(dependency, ast.Tuple):
                        parent_app, parent = dependency.elts
                        if isinstance(parent_app, ast.Constant) and parent_app.value == app:
                            parents.add(ast.literal_eval(parent))
        actual[app] = sorted(migrations - parents)
    forked = {app: leaves for app, leaves in actual.items() if len(leaves) != 1}
    assert not forked, f"these apps have more than one last migration; join them first: {forked}"
    stale = {app: leaves[0] for app, leaves in actual.items() if leaves != [heads[app]]}
    assert not stale, (
        "a migration was added. In deploy/contracts/models.json, under migration_heads, set: "
        + ", ".join(f'"{app}": "{head}"' for app, head in stale.items())
    )


def test_operator_escrow_contract_covers_archive_and_setup_continuity_keys():
    setup = variables("scripts/cloud_setup/secrets.py", "GENERATED", "CONTINUITY_EXTRA")
    archive = variables("backend/cloud_contracts/continuity.py", "CONTINUITY_KEYS")["CONTINUITY_KEYS"]
    fixture = json.loads(read("deploy/contracts/continuity.json"))
    expected = set(archive) | set(setup["GENERATED"]) | set(setup["CONTINUITY_EXTRA"])
    assert set(fixture["keys"]) == expected - {"FREE_TICK_SECRET"}


def test_free_profile_uses_the_published_backend_image():
    assert "image_target" not in json.loads(read("deploy/cloud/roles.json"))["free"]
    assert "published backend image digest" in read("deploy/cloud/free.env.example")


@pytest.mark.parametrize("path", CADDY_FILES)
def test_bare_crawler_handle_routes_to_page_dispatcher(path):
    assert re.search(r"handle @profile_crawler \{\s+rewrite \* /share/pages/\{re\.profile_card\.1\}/", read(path))


@pytest.mark.parametrize("path", (*CADDY_FILES, "deploy/storage.caddy", "deploy/control-plane-true.caddy"))
def test_every_public_caddy_proxy_strips_the_client_tunnel_header(path):
    source = read(path)
    proxies = re.findall(r"^([ \t]*)reverse_proxy [^\n]+\{\n(.*?)^\1\}", source, re.M | re.S)
    count = len(re.findall(r"^[ \t]*reverse_proxy ", source, re.M))
    assert count and len(proxies) == count
    for _, proxy in proxies:
        assert "header_up -X-SpaceWorks-Control-Tunnel" in [line.strip() for line in proxy.splitlines()]


@pytest.mark.parametrize("path", NGINX_FILES)
def test_every_public_nginx_proxy_strips_the_client_tunnel_header(path):
    proxies = re.findall(r"^\s*proxy_pass [^\n]+\n\s*[^\n]+", read(path), re.M)
    assert proxies
    for proxy in proxies:
        assert proxy.splitlines()[-1].strip() == 'proxy_set_header X-SpaceWorks-Control-Tunnel "";'


def test_generated_nginx_control_plane_proxy_strips_the_client_tunnel_header():
    assert "proxy_set_header X-SpaceWorks-Control-Tunnel" in read("frontend/docker-entrypoint.d/40-control-plane.sh")


def test_fly_release_app_has_an_explicit_one_run_policy():
    release = tomllib.loads(read("deploy/fly/fly.release.toml"))
    assert release["restart"] == [{"policy": "never"}]


def test_install_rehearsal_requires_the_old_release_ref_explicitly():
    script = read("scripts/ci/install-rehearsal.sh")
    assert 'OLD_REF="${REHEARSAL_OLD_REF:-}"' in script
    assert script.index('[[ -n "$OLD_REF" ]]') < script.index('git -C "$root" show')


@pytest.mark.skipif(SH is None, reason="requires sh")
def test_version_bump_validates_staged_files_and_is_retryable(tmp_path):
    inputs = {
        "VERSION": "1.0.0\n",
        "backend/config/settings_schema.py": '{"VERSION": "1.0.0"}\n',
        "frontend/openapi-schema.json": '{ "info": { "version": "1.0.0" } }\n',
        "README.md": "# No badge\n",
    }
    for relative in ("scripts/bump-version.sh", "scripts/ci/check_version_bump.py"):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((ROOT / relative).read_bytes())
    (tmp_path / "docs").mkdir()
    for relative, contents in inputs.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding="utf-8", newline="\n")

    def bump():
        return subprocess.run([SH, "scripts/bump-version.sh", "1.1.0"], cwd=tmp_path,
                              text=True, capture_output=True, timeout=15)

    failed = bump()
    assert (failed.returncode, failed.stderr) == (1, "error: README.md is missing README version badge.\n")
    for relative, contents in inputs.items():
        assert (tmp_path / relative).read_text(encoding="utf-8") == contents
    assert not (tmp_path / "docs/release-1.1.0.md").exists()
    assert not list(tmp_path.glob(".version-bump-*"))

    (tmp_path / "README.md").write_text(
        '<img src="badge/version-1.0.0-blue" alt="Version 1.0.0">\n', encoding="utf-8", newline="\n")
    succeeded = bump()
    assert succeeded.returncode == 0, succeeded.stderr
    assert (tmp_path / "VERSION").read_text() == "1.1.0\n"
    assert json.loads((tmp_path / "frontend/openapi-schema.json").read_text())["info"]["version"] == "1.1.0"
    assert 'alt="Version 1.1.0"' in (tmp_path / "README.md").read_text()
    assert (tmp_path / "docs/release-1.1.0.md").read_text().startswith("# SpaceWorks 1.1.0\n")

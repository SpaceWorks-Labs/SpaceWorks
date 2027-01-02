"""A release becomes visible only with every installer asset, and a failed run can be run again."""
import hashlib
from pathlib import Path
import re
import shutil
import subprocess

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
TAG = "v1.0.0-main.7.abcdef012345"
NAMES = ("install.sh", "spaceworks-1.0.0-main.7.abcdef012345.tar.gz", "release.json")
SIGNED = ("SHA256SUMS", "SHA256SUMS.sig", "SHA256SUMS.pem")

# `gh` as a shell function: the release is a folder, so the script runs unchanged without a PATH shim.
STUB = r'''
gh() {
  printf '%s\n' "$*" >> calls
  case "$1 $2" in
    "release list") [[ ! -f state/list_fails ]] || return 1; [[ ! -f state/draft ]] || cat state/draft ;;
    "release view") ls state/assets ;;
    "release create") printf 'true\n' > state/draft ;;
    "release upload")
      shift 3
      for file in "$@"; do
        [[ "$file" == --clobber || "${file##*/}" == "${LOSE:-none}" ]] || cp "$file" state/assets/
      done ;;
    "release edit") printf 'false\n' > state/draft ;;
    *) return 9 ;;
  esac
}
export -f gh
'''


def bash():
    git = shutil.which("git")
    local = Path(git).resolve().parents[1] / "bin/bash.exe" if git else None
    return str(local) if local and local.exists() else shutil.which("bash")


def load(relative):
    return yaml.safe_load((ROOT / relative).read_text(encoding="utf-8"))


@pytest.fixture
def release(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "state/assets").mkdir(parents=True)
    sums = ""
    for name in NAMES:
        (tmp_path / "assets" / name).write_bytes(name.encode())
        sums += f"{hashlib.sha256(name.encode()).hexdigest()}  {name}\n"
    for name in SIGNED:
        (tmp_path / "assets" / name).write_bytes(sums.encode())

    def run(**extra):
        (tmp_path / "calls").write_text("")
        env = {"TAG": TAG, "SHA": "a" * 40, "TITLE": "SpaceWorks 1.0.0", "NOTES": "n", "ASSET_DIR": "assets", **extra}
        exports = "".join(f"export {key}='{value}'\n" for key, value in env.items())
        script = (ROOT / "scripts/ci/publish-release.sh").as_posix()
        result = subprocess.run([bash(), "-c", f"{STUB}{exports}bash '{script}'"], cwd=tmp_path,
                                capture_output=True, text=True, timeout=60)
        calls = [line.split()[1] for line in (tmp_path / "calls").read_text().splitlines()]
        draft = tmp_path / "state/draft"
        return result, calls, draft.read_text().strip() if draft.exists() else None

    return tmp_path, run


def test_first_run_publishes_only_after_the_assets_are_attached(release):
    tmp, run = release
    result, calls, draft = run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert calls == ["list", "create", "upload", "view", "edit"] and draft == "false"
    assert sorted(path.name for path in (tmp / "state/assets").iterdir()) == sorted(NAMES + SIGNED)


def test_a_lost_upload_leaves_a_draft_and_the_rerun_finishes_it(release):
    _, run = release
    result, calls, draft = run(LOSE="SHA256SUMS.sig")
    assert result.returncode == 1 and "edit" not in calls and draft == "true"
    result, calls, draft = run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert "create" not in calls and draft == "false"


def test_a_complete_published_release_is_left_alone(release):
    _, run = release
    run()
    result, calls, _ = run()
    assert result.returncode == 0 and calls == ["list", "view"]


@pytest.mark.parametrize("broken", ["missing", "checksum", "list"])
def test_nothing_is_created_from_incomplete_or_unreadable_state(release, broken):
    tmp, run = release
    if broken == "missing":
        (tmp / "assets/SHA256SUMS.pem").unlink()
    elif broken == "checksum":
        (tmp / "assets/release.json").write_bytes(b"other")
    else:
        (tmp / "state/list_fails").write_text("")
    result, calls, draft = run()
    assert result.returncode != 0 and draft is None and "create" not in calls


def test_each_platform_builds_natively_and_tags_need_both():
    jobs = load(".github/workflows/release.yml")["jobs"]
    matrix = jobs["build"]["strategy"]["matrix"]
    assert {row["arch"]: row["runner"] for row in matrix["include"]} == {
        "amd64": "ubuntu-latest", "arm64": "ubuntu-24.04-arm"}
    assert not any("setup-qemu" in step.get("uses", "") for step in jobs["build"]["steps"])
    join = next(step for step in jobs["publish"]["steps"] if "imagetools create" in step.get("run", ""))
    assert '"${#sources[@]}" == 2' in join["run"]
    assert jobs["publish"]["needs"] == ["prepare", "build"]


def test_the_pull_request_rehearsal_builds_the_same_images_and_can_publish_nothing():
    relative = ".github/workflows/release-rehearsal.yml"
    document = load(relative)
    jobs = load(".github/workflows/release.yml")["jobs"]
    assert document["permissions"] == {"contents": "read"}
    assert not any("permissions" in job for job in document["jobs"].values())
    text = (ROOT / relative).read_text(encoding="utf-8")
    assert not re.search(r"docker/login-action|push=true|cosign |gh release", text)
    assert document["jobs"]["images"]["strategy"]["matrix"] == jobs["build"]["strategy"]["matrix"]
    for job in (document["jobs"]["images"], jobs["build"]):
        assert any(step.get("uses") == "./.github/actions/build-release-image" for step in job["steps"])


def test_the_image_verification_only_asks_for_directories_the_release_image_ships():
    verify = (ROOT / "scripts/ci/verify-published-backend.sh").read_text(encoding="utf-8")
    dockerfile = (ROOT / "backend/Dockerfile").read_text(encoding="utf-8")
    assert 'Path("/app/deploy/cloud")' not in verify
    listed = re.search(r"for templates in \(([^)]*)\)", verify).group(1)
    for name in re.findall(r'"([^"]+)"', listed):
        assert f"/app/deploy/{name}/\n" in dockerfile, name


def test_images_are_verified_before_anything_is_promoted():
    steps = load(".github/actions/promote-release/action.yml")["runs"]["steps"]
    names = [step.get("name", "") for step in steps]
    verified = names.index("Verify immutable release images are pullable")
    assert verified < names.index("Promote images to rolling tags") < names.index("Mark this GitHub Release as latest")


@pytest.mark.parametrize(("tags", "status"), [
    ([], 0), ([TAG], 0), (["v1.0.0-main.6.000000000000"], 1), (["v1.0.0"], 1),
])
def test_rerunning_all_jobs_accepts_its_own_tag_only(tmp_path, tags, status):
    (tmp_path / "VERSION").write_text("1.0.0\n")
    refs = "\\n".join(f"refs/tags/{tag}" for tag in tags)
    script = (ROOT / "scripts/ci/prepare-release.sh").as_posix()
    stub = (
        'gh() { case "$*" in *contents/VERSION*) printf "0.9.3" | base64 ;; '
        f"*) printf '{refs}\\n' ;; esac; }}\nexport -f gh\n"
        f"export GITHUB_SHA=abcdef012345{'0' * 28} GITHUB_RUN_NUMBER=7 GITHUB_REPOSITORY=o/r "
        "GITHUB_REPOSITORY_OWNER=O GITHUB_EVENT_NAME=push GITHUB_OUTPUT=out BEFORE=" + "b" * 40 + "\n"
    )
    result = subprocess.run([bash(), "-c", f"{stub}bash '{script}'"], cwd=tmp_path,
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == status, result.stdout + result.stderr


@pytest.mark.parametrize("event", ["push", "workflow_dispatch"])
@pytest.mark.parametrize(("draft", "status"), [("false", 1), ("true", 0)])
def test_a_published_version_stops_the_run_before_any_build(tmp_path, event, draft, status):
    (tmp_path / "VERSION").write_text("1.0.0\n")
    script = (ROOT / "scripts/ci/prepare-release.sh").as_posix()
    stub = (
        'gh() { case "$*" in *contents/VERSION*) printf "0.9.3" | base64 ;; '
        f'"release list"*) echo {draft} ;; *) : ;; esac; }}\nexport -f gh\n'
        f"export GITHUB_SHA=abcdef012345{'0' * 28} GITHUB_RUN_NUMBER=7 GITHUB_REPOSITORY=o/r "
        f"GITHUB_REPOSITORY_OWNER=O GITHUB_EVENT_NAME={event} GITHUB_OUTPUT=out BEFORE=" + "b" * 40 + "\n"
    )
    result = subprocess.run([bash(), "-c", f"{stub}bash '{script}'"], cwd=tmp_path,
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == status, result.stdout + result.stderr
    assert (tmp_path / "out").exists() == (status == 0)
    assert load(".github/workflows/release.yml")["jobs"]["build"]["needs"] == "prepare"


def test_both_frontend_platforms_are_checked_before_the_release_job(tmp_path):
    jobs = load(".github/workflows/release.yml")["jobs"]
    step = next(row for row in jobs["publish"]["steps"]
                if row.get("run") == "bash scripts/ci/verify-published-frontend.sh")
    assert step["if"] == "matrix.image == 'spaceworks-frontend'"
    assert "publish" in jobs["github-release"]["needs"]
    script = (ROOT / "scripts/ci/verify-published-frontend.sh").as_posix()
    stub = 'docker() { echo "$1 $*" >> calls; [[ "$1 $*" != *"run "*arm64* ]] || return "${BROKEN:-0}"; }\nexport -f docker\n'
    for broken, status in (("0", 0), ("1", 1)):
        (tmp_path / "calls").write_text("")
        command = f"{stub}export IMAGE=img BROKEN={broken}\nbash '{script}'"
        result = subprocess.run([bash(), "-c", command], cwd=tmp_path, capture_output=True, text=True, timeout=60)
        assert result.returncode == status, result.stdout + result.stderr
    calls = (tmp_path / "calls").read_text()
    for platform in ("linux/amd64", "linux/arm64"):
        assert f"pull --platform {platform} img" in calls and f"run --rm --platform {platform}" in calls


def test_the_failed_update_rehearsal_reaches_the_container_and_parses():
    main = (ROOT / "scripts/ci/install-rehearsal.sh").read_text(encoding="utf-8")
    name = "install-rehearsal-failure.sh"
    assert re.search(rf"cp .*{re.escape(name)}", main) and f"source /rehearsal/{name}" in main
    assert "failure) failure_scenario" in main
    scenario = (ROOT / "scripts/ci" / name).read_text(encoding="utf-8")
    for stage in ("registry stop", "migration", "health", "good"):
        assert stage in scenario
    for path in ("scripts/ci/install-rehearsal.sh", f"scripts/ci/{name}"):
        assert subprocess.run([bash(), "-n", path], cwd=ROOT, timeout=30).returncode == 0

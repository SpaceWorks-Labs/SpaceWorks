"""The release-asset installer (decision 232): build script, workflow wiring and install.sh behaviour.

`install.sh` runs on a user's server under plain `sh`. Here its network edge is a fake `curl`
that serves local files, so checksum/signature handling, forward-only refusal and the hand-off
to the verified bundle are exercised without GitHub. The Docker rehearsal covers the real flow.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
STANDALONE = ROOT / "scripts/installer/standalone-install.sh"
VERSION = "1.0.0-main.7.abcdef012345"
COMMIT = "abcdef012345" + "0" * 28
REPO = "SpaceWorks-Labs/SpaceWorks"
SH = shutil.which("sh")
BASH = shutil.which("bash")
pytestmark = pytest.mark.skipif(not SH or not BASH, reason="requires sh and bash")


def test_standalone_installer_is_posix_sh_wrapped_in_main():
    text = STANDALONE.read_text()
    assert text.startswith("#!/bin/sh\n") and text.rstrip().endswith('main "$@"')
    assert len(text.splitlines()) < 300
    for bashism in ("[[", "${!", "<<<", "mapfile"):
        assert bashism not in text, bashism
    # Keywords are only bashisms as commands; "local volumes" appears in the help prose.
    assert not re.search(r"(?m)^\s*(local|declare|function)\s", text)
    assert subprocess.run([SH, "-n", str(STANDALONE)]).returncode == 0
    # Helpers arrive in the verified bundle: this file never fetches or sources unverified code.
    assert "release-fetch" not in text and "raw.githubusercontent" not in text
    assert "token.actions.githubusercontent.com" in text and "release\\\\.yml" in text


def test_legacy_raw_main_install_sh_is_a_stub_for_the_release_asset():
    stub = (ROOT / "install.sh").read_text()
    assert stub.startswith("#!/bin/sh\n") and len(stub.splitlines()) < 40
    assert "releases/latest/download/install.sh" in stub and 'sh "$tmp" "$@"' in stub
    assert subprocess.run([SH, "-n", str(ROOT / "install.sh")]).returncode == 0


@pytest.mark.parametrize("bad_repo", [
    "../evil/repo", "owner/..", "owner/repo/extra", "owner/repo?x=1", "owner/repo#frag", "not a/repo", "-bad/repo",
    "owner/repo\nx", "x\nowner/repo", "owner/.", "owner/", "/repo", "ow_ner/repo", "noslash",
])
def test_legacy_install_sh_refuses_unsafe_repository_slugs_before_network(tmp_path, bad_repo):
    bins = tmp_path / "bin"
    bins.mkdir()
    curl = bins / "curl"
    curl.write_text('#!/bin/sh\necho "$*" >> "$CURL_LOG"\nexit 22\n')
    curl.chmod(0o755)
    log = tmp_path / "curl.log"
    env = {**os.environ, "PATH": f"{bins}{os.pathsep}{os.environ['PATH']}", "CURL_LOG": str(log),
           "SPACEWORKS_REPOSITORY": bad_repo}
    res = subprocess.run([SH, str(ROOT / "install.sh")], env=env, capture_output=True, text=True, timeout=10)
    assert res.returncode == 64
    assert not log.exists()


def test_release_workflow_publishes_signed_installer_assets():
    workflow = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())
    assets = workflow["jobs"]["assets"]
    assert assets["permissions"] == {"contents": "read", "id-token": "write"}
    uses = [step.get("uses", "") for step in assets["steps"]]
    assert any(item.startswith("sigstore/cosign-installer@") for item in uses)
    script = "\n".join(step.get("run", "") for step in assets["steps"])
    assert "scripts/release-assets.sh" in script and "cosign sign-blob --yes" in script
    assert "SHA256SUMS.sig" in script and "SHA256SUMS.pem" in script
    release = workflow["jobs"]["github-release"]
    assert "assets" in release["needs"]
    create = next(step for step in release["steps"] if step.get("name") == "Create GitHub Release")
    assert create["run"] == "bash scripts/ci/publish-release.sh"
    assert create["env"]["ASSET_DIR"] == "release-assets"
    assert "cosign verify-blob" in script
    assert workflow["concurrency"] == {"group": "release-publication", "queue": "max"}
    assert "id-token" not in workflow["permissions"]  # only the signing job may mint OIDC tokens


def test_release_assets_script_builds_a_checksummed_bundle(tmp_path):
    out = tmp_path / "out"
    run = subprocess.run([BASH, str(ROOT / "scripts/release-assets.sh"), VERSION, COMMIT, str(out)],
                         capture_output=True, text=True, timeout=120)
    if run.returncode != 0 and "VERSION differs" in run.stderr:
        pytest.skip("repository VERSION is not the fixture series")
    assert run.returncode == 0, run.stderr
    assert sorted(path.name for path in out.iterdir()) == sorted(
        ["install.sh", f"spaceworks-{VERSION}.tar.gz", "release.json", "SHA256SUMS"])
    sums = dict(line.split(None, 1)[::-1] for line in (out / "SHA256SUMS").read_text().splitlines())
    for name, digest in ((n.strip().lstrip("*"), d) for n, d in sums.items()):
        assert hashlib.sha256((out / name).read_bytes()).hexdigest() == digest
    assert json.loads((out / "release.json").read_text()) == {"version": VERSION, "commit": COMMIT}
    manifest = subprocess.run([BASH, "-c", 'source "$H"; host_bundle_files; printf "%s\\n" "${HOST_BUNDLE_FILES[@]}"'],
                              env={**os.environ, "H": str(ROOT / "scripts/install-host-bundle.sh")},
                              capture_output=True, text=True, check=True).stdout.split()
    with tarfile.open(out / f"spaceworks-{VERSION}.tar.gz") as archive:
        names = {m.name.split("/", 1)[1] for m in archive if m.isfile()}
    assert set(manifest) <= names and "scripts/installer/install-entry.sh" in names


def test_release_assets_script_refuses_a_commit_that_does_not_match_the_version(tmp_path):
    run = subprocess.run([BASH, str(ROOT / "scripts/release-assets.sh"), VERSION, "f" * 40, str(tmp_path)],
                         capture_output=True, text=True, timeout=30)
    assert run.returncode == 64


@pytest.fixture
def host(tmp_path):
    """A fake network (curl) and host (uname, docker) around the real install.sh."""
    bins, served, tree = tmp_path / "bin", tmp_path / "served", tmp_path / "tree"
    bins.mkdir(); served.mkdir()
    entry = tree / f"spaceworks-{VERSION}/scripts/installer/install-entry.sh"
    entry.parent.mkdir(parents=True)
    entry.write_text('#!/usr/bin/env bash\nprintf "%s|%s|%s|%s\\n" "$SPACEWORKS_STAGED_VERSION" '
                     '"$SPACEWORKS_STAGED_COMMIT" "$SPACEWORKS_STAGED_SHA256" "$*" > "$ENTRY_LOG"\n')
    tarball = served / f"spaceworks-{VERSION}.tar.gz"
    with tarfile.open(tarball, "w:gz") as archive:
        archive.add(tree / f"spaceworks-{VERSION}", arcname=f"spaceworks-{VERSION}")
    (served / "release.json").write_text(json.dumps({"version": VERSION, "commit": COMMIT}))
    sums = "".join(f"{hashlib.sha256((served / n).read_bytes()).hexdigest()} *{n}\n"
                   for n in (tarball.name, "release.json"))
    (served / "SHA256SUMS").write_text(sums)
    (bins / "curl").write_text(f'''#!/bin/sh
out=''; fmt=''; url=''
while [ $# -gt 0 ]; do case $1 in -o) out=$2; shift ;; -w) fmt=$2; shift ;; http*) url=$1 ;; esac; shift; done
echo "$url" >> "$CURL_LOG"
case $fmt in *redirect_url*) printf 'https://github.com/{REPO}/releases/tag/v{VERSION}'; exit 0 ;; esac
url=${{url%%[?]*}}; f="$SERVED/${{url##*/}}"; [ -f "$f" ] || exit 22
if [ -n "$out" ]; then cp "$f" "$out"; else cat "$f"; fi
''')
    (bins / "uname").write_text('#!/bin/sh\n[ "$1" = -m ] && echo x86_64 || echo "${TEST_KERNEL:-Linux}"\n')
    (bins / "docker").write_text("#!/bin/sh\nexit 0\n")
    for tool in bins.iterdir():
        tool.chmod(0o755)
    env = {**os.environ, "PATH": f"{bins}{os.pathsep}{os.environ['PATH']}", "SERVED": str(served),
           "CURL_LOG": str(tmp_path / "curl.log"), "ENTRY_LOG": str(tmp_path / "entry.log"),
           "SPACEWORKS_DIR": str(tmp_path / "installed"), "TMPDIR": str(tmp_path), "SPACEWORKS_MIN_FREE_KB": "1"}
    for name in ("SPACEWORKS_VERSION", "SPACEWORKS_REPOSITORY", "SPACEWORKS_FRONTEND"):
        env.pop(name, None)
    return tmp_path, served, bins, env


def install(host, *args, **env):
    tmp, _, _, base = host
    return subprocess.run([SH, str(STANDALONE), *args], env={**base, **env}, capture_output=True,
                          text=True, timeout=60, cwd=tmp)


def test_verified_bundle_is_handed_to_the_entry_with_its_facts(host):
    result = install(host, "--frontend", "api-only")
    assert result.returncode == 0, result.stdout + result.stderr
    version, commit, digest, args = (host[0] / "entry.log").read_text().strip().split("|")
    assert (version, commit, args) == (VERSION, COMMIT, "--frontend api-only")
    assert digest == hashlib.sha256((host[1] / f"spaceworks-{VERSION}.tar.gz").read_bytes()).hexdigest()
    assert "Only the checksum was verified" in result.stdout
    assert "\033[" not in result.stdout  # no colour when not a terminal
    assert not list(host[0].glob(".spaceworks-stage.*"))


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes are required")
def test_the_verified_install_publishes_an_owner_only_log(host):
    root = host[0] / "installed"
    root.mkdir()
    log = root / "install.log"
    log.write_text("previous log")
    log.chmod(0o644)

    result = install(host)

    assert result.returncode == 0, result.stderr
    assert "sha256 ok: release.json" in log.read_text()
    assert log.stat().st_mode & 0o777 == 0o600
    assert list(root.glob(".install-log.*")) == []
    assert list(host[0].glob("spaceworks-install.*")) == []


def test_tampered_bundle_is_refused_before_anything_runs(host):
    (host[1] / f"spaceworks-{VERSION}.tar.gz").write_bytes(b"tampered")
    result = install(host)
    assert result.returncode != 0 and "Checksum mismatch" in result.stderr
    assert not (host[0] / "entry.log").exists()


def test_cosign_present_but_signature_assets_missing_is_refused_with_a_clear_message(host):
    tmp, _served, bins, _ = host  # decision 253(d): no .sig/.pem is served
    cosign = bins / "cosign"
    cosign.write_text("#!/bin/sh\nexit 0\n"); cosign.chmod(0o755)
    result = install(host)
    assert result.returncode != 0 and "unsigned or its signature assets are missing" in result.stderr
    assert not (tmp / "entry.log").exists()


def test_cosign_failure_refuses_and_success_is_reported(host):
    tmp, served, bins, _ = host
    (served / "SHA256SUMS.sig").write_text("sig"); (served / "SHA256SUMS.pem").write_text("pem")
    cosign = bins / "cosign"
    cosign.write_text('#!/bin/sh\nprintf "%s\\n" "$*" > "$COSIGN_LOG"\nexit "${COSIGN_EXIT:-0}"\n'); cosign.chmod(0o755)
    env = {"COSIGN_LOG": str(tmp / "cosign.log")}
    bad = install(host, COSIGN_EXIT="1", **env)
    assert bad.returncode != 0 and "cosign signature" in bad.stderr and not (tmp / "entry.log").exists()
    good = install(host, **env)
    assert good.returncode == 0 and "cosign signature ok" in good.stdout
    call = (tmp / "cosign.log").read_text()
    assert "verify-blob" in call and "https://token.actions.githubusercontent.com" in call
    assert "SpaceWorks-Labs/SpaceWorks" in call and "release" in call


def test_downgrade_is_refused_before_download(host):
    root = host[0] / "installed"
    root.mkdir()
    version_prefix, build, _ = VERSION.rsplit(".", 2)
    (root / ".spaceworks-version").write_text(f"{version_prefix}.{int(build) + 1}.aaaaaaaaaaaa\n")
    result = install(host)
    assert result.returncode != 0 and "forward-only" in result.stderr
    assert not (host[0] / "entry.log").exists()
    assert not any(line.endswith(".tar.gz") for line in (host[0] / "curl.log").read_text().splitlines())


@pytest.mark.parametrize("args", [("--version", "latest"), ("--repo", "not a repo"), ("--repo",)])
def test_invalid_options_fail_before_any_network_use(host, args):
    result = install(host, *args)
    assert result.returncode != 0
    assert not (host[0] / "curl.log").exists()


def test_uninstall_without_an_install_and_help_have_no_effects(host):
    assert install(host, "--help").returncode == 0
    result = install(host, "--uninstall")
    assert result.returncode != 0 and "No SpaceWorks install" in result.stderr
    assert not (host[0] / "curl.log").exists()


def test_macos_is_refused_in_one_clear_sentence_before_any_download(host):
    result = install(host, TEST_KERNEL="Darwin")
    assert result.returncode != 0
    assert "macOS cannot run a SpaceWorks server" in result.stderr and "docs/install-and-update.md" in result.stderr
    assert not (host[0] / "curl.log").exists() and not (host[0] / "entry.log").exists()


@pytest.mark.parametrize("script", ["install.sh", "setup.sh", "scripts/installer/install-entry.sh"])
def test_every_entry_point_refuses_macos_before_doing_anything(host, script):
    copy = host[0] / "checkout" / script
    copy.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / script, copy)
    result = subprocess.run([BASH, str(copy)], env={**host[3], "TEST_KERNEL": "Darwin"},
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 64 and "macOS cannot run a SpaceWorks server" in result.stderr
    assert not (host[0] / "curl.log").exists()


def test_the_install_guides_name_only_the_platforms_the_installer_accepts():
    for name in ("README.md", "docs/install-and-update.md", "docs/hosting/index.md", "docs/hosting/quick-install.md",
                 "docs/setup-for-makerspaces.md"):
        # Commands stay out: checking a download's checksum works on a Mac too.
        prose = re.sub(r"```.*?```", "", (ROOT / name).read_text(encoding="utf-8"), flags=re.S)
        text = " ".join(prose.split())
        for sentence in re.split(r"(?<=[.:;])\s", text):
            if re.search(r"macOS|\bMac\b|Darwin", sentence):
                assert re.search(r"not |cannot|never", sentence), f"{name}: {sentence}"
    guide = (ROOT / "docs/install-and-update.md").read_text(encoding="utf-8")
    assert "WSL2" in guide and "Ubuntu" in guide


def published(host, *releases):
    """Serve GitHub's release list and one record per tag."""
    records = [{"tag_name": f"v{version}", "body": 'notes with "draft": true and "prerelease": true', "draft": draft,
                "prerelease": prerelease} for version, draft, prerelease in releases]
    (host[1] / "releases").write_text(json.dumps(records, indent=2))
    for record in records:
        (host[1] / record["tag_name"]).write_text(json.dumps(record, indent=2))


def test_a_series_version_skips_a_newer_prerelease(host):
    published(host, ("1.0.0-main.9.bbbbbbbbbbbb", False, True), (VERSION, False, False))
    result = install(host, "--version", "1.0.0")
    assert result.returncode == 0, result.stderr
    assert (host[0] / "entry.log").read_text().startswith(VERSION + "|")


@pytest.mark.parametrize("draft,prerelease", [(False, True), (True, False)])
@pytest.mark.parametrize("wanted", ["1.0.0", VERSION])
def test_a_draft_or_prerelease_is_never_installed(host, wanted, draft, prerelease):
    published(host, (VERSION, draft, prerelease))
    result = install(host, "--version", wanted)
    assert result.returncode != 0 and re.search("prerelease|No published release", result.stderr)
    assert not (host[0] / "entry.log").exists()


def test_the_full_version_of_a_published_release_installs(host):
    published(host, (VERSION, False, False))
    result = install(host, "--version", VERSION)
    assert result.returncode == 0, result.stderr


def test_a_quote_in_the_temporary_folder_does_not_break_the_install(host):
    odd = host[0] / "o'neil"
    odd.mkdir()
    result = install(host, TMPDIR=str(odd))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "using /tmp" in result.stderr and list(odd.iterdir()) == []


def test_rehearsal_fixture_serves_installer_assets():
    text = (ROOT / "scripts/ci/install_rehearsal_fixture.py").read_text()
    assert "releases/latest/download/" in text and "releases/download/" in text
    assert re.search(r"release-assets\.sh", text)


def test_release_assets_refuse_crlf_before_creating_output(tmp_path):
    scripts = tmp_path / "scripts"
    (scripts / "installer").mkdir(parents=True)
    shutil.copyfile(ROOT / "scripts/release-assets.sh", scripts / "release-assets.sh")
    (scripts / "install-host-bundle.sh").write_bytes(
        b"host_bundle_files() { HOST_BUNDLE_FILES=(scripts/update.sh); }\n"
    )
    (scripts / "update.sh").write_bytes(b"#!/bin/sh\r\nexit 0\r\n")
    (scripts / "installer/standalone-install.sh").write_bytes(b"#!/bin/sh\nexit 0\n")

    out = tmp_path / "out"
    result = subprocess.run(
        [BASH, str(scripts / "release-assets.sh"), VERSION, COMMIT, str(out)],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 1
    assert result.stderr.strip() == "Release bundle file uses CRLF: scripts/update.sh"
    assert not out.exists()


def test_both_install_stages_ask_for_the_same_free_disk():
    limit = 'MIN_FREE_KB="${SPACEWORKS_MIN_FREE_KB:-10485760}"'
    message = "At least $((MIN_FREE_KB / 1048576)) GB of free disk is needed; "
    for name in ("standalone-install.sh", "install-runtime.sh"):
        source = (ROOT / "scripts/installer" / name).read_text(encoding="utf-8")
        assert source.count("MIN_FREE_KB=") == 1 and limit in source, name
        assert message in source, name
    for name in ("README.md", "docs/install-and-update.md", "docs/hosting/quick-install.md", "docs/hosting/index.md",
                 "docs/self-hosting.md"):
        assert re.search(r"10 GB (of )?free", (ROOT / name).read_text(encoding="utf-8")), name

"""Exercise the engineering guide's unattended wrapper with local release assets."""

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GUIDE = ROOT / "docs/ENGINEERING-DECISIONS.md"
RELEASE = "1.0.0-main.7.abcdef012345"
REPO = "SpaceWorks-Labs/SpaceWorks"
TOOLS = ("sh", "grep", "mktemp", "sha256sum", "awk", "rm", "rmdir", "cp")


def _script(path, text):
    path.write_text(text, encoding="utf-8", newline="\n")
    path.chmod(0o700)


@pytest.fixture
def unattended(tmp_path):
    tools = {tool: shutil.which(tool) for tool in TOOLS}
    if os.name != "posix" or not all(tools.values()):
        pytest.skip("the Linux wrapper requires POSIX shell tools including sha256sum")

    tool_dir = tmp_path / "bin"
    tool_dir.mkdir()
    for tool, path in tools.items():
        (tool_dir / tool).symlink_to(path)

    guide = GUIDE.read_text(encoding="utf-8")
    section = guide.split("### Verified unattended installation\n", 1)[1]
    blocks = section.split("```", 2)
    assert len(blocks) == 3 and blocks[1].startswith("sh\n")
    entry = tmp_path / "verify.sh"
    _script(entry, blocks[1].removeprefix("sh\n"))

    assets = tmp_path / "assets"
    assets.mkdir()
    installer = assets / "install.sh"
    _script(installer, '#!/bin/sh\nprintf "%s\\n" "$@" > "$LAUNCHED"\n')
    digest = hashlib.sha256(installer.read_bytes()).hexdigest()
    for filename, contents in (
        ("SHA256SUMS", f"{digest}  install.sh\n"),
        ("SHA256SUMS.sig", "fixture signature\n"),
        ("SHA256SUMS.pem", "fixture certificate\n"),
    ):
        (assets / filename).write_text(contents, encoding="utf-8")
    _script(tool_dir / "curl", f"""#!/bin/sh
set -eu
while [ "$#" -gt 0 ]; do
  case "$1" in https://*) url=$1 ;; -o) out=$2; shift ;; esac
  shift
done
case "$url" in
  "https://github.com/{REPO}/releases/download/v{RELEASE}/"*) ;;
  *) exit 50 ;;
esac
asset="$SERVED/${{url##*/}}"
[ -f "$asset" ] || exit 22
cp -- "$asset" "$out"
""")
    _script(tool_dir / "cosign", f"""#!/bin/sh
set -eu
[ "$1" = verify-blob ]
[ "$2" = --certificate ]
[ -f "$3" ]
[ "$4" = --signature ]
[ -f "$5" ]
[ "$6" = --certificate-identity ]
[ "$7" = 'https://github.com/{REPO}/.github/workflows/release.yml@refs/heads/main' ]
[ "$8" = --certificate-oidc-issuer ]
[ "$9" = 'https://token.actions.githubusercontent.com' ]
shift 9
[ -f "$1" ]
exit "$VERIFY_STATUS"
""")
    launched = tmp_path / "launched"
    env = {
        "PATH": str(tool_dir), "TMPDIR": str(tmp_path), "SERVED": str(assets),
        "RELEASE_VERSION": RELEASE, "VERIFY_STATUS": "0", "LAUNCHED": str(launched),
        "ANSWERS_FILE": str(tmp_path / "private answers.json"),
    }
    return [str(tool_dir / "sh"), str(entry)], env, assets, launched


@pytest.mark.parametrize(("failure", "status", "message"), (
    ("missing_verifier", 1, "Cosign is required"),
    ("missing_signature", 22, ""),
    ("missing_certificate", 22, ""),
    ("wrong_identity_or_signature", 1, ""),
    ("tampered_installer", 1, "Installer checksum mismatch"),
    ("duplicate_checksum", 1, "Expected one install.sh checksum"),
    ("invalid_version", 1, ""),
))
def test_unattended_wrapper_refuses_before_launch(unattended, failure, status, message):
    command, env, assets, launched = unattended
    if failure == "missing_verifier":
        (Path(env["PATH"]) / "cosign").unlink()
    elif failure == "missing_signature":
        (assets / "SHA256SUMS.sig").unlink()
    elif failure == "missing_certificate":
        (assets / "SHA256SUMS.pem").unlink()
    elif failure == "wrong_identity_or_signature":
        env["VERIFY_STATUS"] = "1"
    elif failure == "tampered_installer":
        _script(assets / "install.sh", "#!/bin/sh\nexit 99\n")
    elif failure == "duplicate_checksum":
        sums = assets / "SHA256SUMS"
        sums.write_bytes(sums.read_bytes() * 2)
    else:
        env["RELEASE_VERSION"] = "1.0.0"

    result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=20)
    assert result.returncode == status, result.stdout + result.stderr
    if message:
        assert message in result.stderr
    assert not launched.exists()


def test_unattended_wrapper_launches_only_the_pinned_verified_installer(unattended):
    command, env, assets, launched = unattended
    result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr
    assert launched.read_text(encoding="utf-8").splitlines() == [
        "--repo", REPO, "--version", RELEASE, "--non-interactive", "--answers-file", env["ANSWERS_FILE"],
    ]
    digest = hashlib.sha256((assets / "SHA256SUMS").read_bytes()).hexdigest()
    assert f"Verified release v{RELEASE}, manifest SHA-256 {digest}" in result.stdout

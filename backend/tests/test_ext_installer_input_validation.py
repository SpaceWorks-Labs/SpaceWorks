"""Regression coverage for whole-value validation at the POSIX shell boundaries."""

import os
import subprocess

import pytest

from tests.test_release_asset_installer import ROOT, SH, VERSION, host, install  # noqa: F401

pytestmark = pytest.mark.skipif(not SH, reason="requires POSIX sh")
# A Windows command line is cut at the first newline, so the script would receive only the valid first line.
argv_newlines = pytest.mark.skipif(os.name == "nt", reason="Windows drops an argument's text after a newline")


@argv_newlines
@pytest.mark.parametrize(("args", "error"), [
    (("--repo", "owner/repo\nunexpected"), "Invalid GitHub owner/repository."),
    (("--version", "1.2.3\nunexpected"),
     "Use --version X.Y.Z (or the full X.Y.Z-main.<run>.<sha> of a published release)."),
])
def test_standalone_checks_the_entire_argument(host, args, error):
    result = install(host, *args)
    assert (result.returncode, result.stderr) == (1, f"error: {error}\n")
    assert not (host[0] / "curl.log").exists()


def test_standalone_checks_the_entire_redirect_tag(host):
    curl = host[2] / "curl"
    curl.write_text(f"#!/bin/sh\nprintf 'v{VERSION}\\nunexpected'\n", encoding="utf-8", newline="\n")
    result = install(host)
    assert result.returncode == 1
    assert result.stderr == "error: No published release was found in SpaceWorks-Labs/SpaceWorks.\n"


def test_standalone_rejects_multiple_digests_for_one_file(host):
    sums = host[1] / "SHA256SUMS"
    line = sums.read_text(encoding="utf-8").splitlines()[0]
    with sums.open("a", encoding="utf-8") as file:
        file.write(line + "\n")
    result = install(host)
    assert (result.returncode, result.stderr) == (
        1, f"error: SHA256SUMS has no entry for spaceworks-{VERSION}.tar.gz.\n",
    )
    assert not (host[0] / "entry.log").exists()


def _entrypoint(tmp_path, script, **settings):
    env = {
        **{name: os.environ[name] for name in ("PATH", "SystemRoot") if name in os.environ},
        "TENANT_CONFIG_PATH": str(tmp_path / "config.js"),
        "WEB_ANALYTICS_HEADERS_PATH": str(tmp_path / "headers.conf"),
        **settings,
    }
    return subprocess.run([SH, str(ROOT / "frontend/docker-entrypoint.d" / script)],
                          env=env, capture_output=True, text=True, timeout=10)


@pytest.mark.parametrize(("field", "value"), [
    ("TENANT_TOKEN", "sample_token\nunexpected"),
    ("TENANT_API_URL", "https://example.test/api\nunexpected"),
])
def test_runtime_config_refuses_multiline_javascript_values(tmp_path, field, value):
    result = _entrypoint(tmp_path, "30-write-config.sh", **{field: value})
    assert (result.returncode, result.stderr) == (1, f"Invalid runtime config: {field} contains unsafe characters\n")
    assert not (tmp_path / "config.js").exists()


@pytest.mark.parametrize("field", [
    "WEB_ANALYTICS_SCRIPT_URL", "WEB_ANALYTICS_COLLECT_URL", "WEB_ANALYTICS_DOMAIN",
    "WEB_TELEMETRY_MIXPANEL_TOKEN", "WEB_TELEMETRY_MIXPANEL_API_HOST",
])
def test_web_analytics_refuses_multiline_values(tmp_path, field):
    settings = {
        "WEB_ANALYTICS_SCRIPT_URL": "https://analytics.example.test/script.manual.js",
        "WEB_ANALYTICS_COLLECT_URL": "https://analytics.example.test/collect",
        "WEB_ANALYTICS_DOMAIN": "example.test",
        "WEB_TELEMETRY_MIXPANEL_TOKEN": "sample-token",
        "WEB_TELEMETRY_MIXPANEL_API_HOST": "https://api.mixpanel.com",
    }
    valid = _entrypoint(tmp_path, "40-web-analytics.sh", **settings)
    assert (valid.returncode, valid.stderr) == (0, "")
    previous = (tmp_path / "config.js").read_bytes()
    settings[field] += "\nunexpected"
    result = _entrypoint(tmp_path, "40-web-analytics.sh", **settings)
    assert (result.returncode, result.stderr) == (1, "Invalid WEB_ANALYTICS configuration\n")
    assert (tmp_path / "config.js").read_bytes() == previous


@argv_newlines
def test_bump_version_rejects_a_multiline_argument_in_its_initial_case_check(tmp_path):
    # Run a copy: the script edits the tree that it lives in, and a missed check must not bump this repository.
    script = tmp_path / "scripts" / "bump-version.sh"
    script.parent.mkdir()
    script.write_bytes((ROOT / "scripts/bump-version.sh").read_bytes())
    (tmp_path / "VERSION").write_text("1.0.0\n", encoding="utf-8", newline="\n")
    result = subprocess.run([SH, str(script), "9999.0.0\n1.0.0"], cwd=tmp_path,
                            capture_output=True, text=True, timeout=10)
    assert (result.returncode, result.stderr) == (2, "usage: bump-version.sh X.Y.Z\n")
    assert (tmp_path / "VERSION").read_text(encoding="utf-8") == "1.0.0\n"

"""A 0.9.x server gets one safe way to 1.0.0 (aud-docs-people r2 F4, F5, F6; decision 2247)."""
import re

import pytest

from tests.docs.test_people_docs import read, section

GUIDE = "docs/upgrade-to-1.0.0.md"
MENU = "1) Update to this release"


@pytest.mark.parametrize("name", [GUIDE, "docs/how-to/upgrade-safely.md", "docs/hosting/upgrades.md"])
def test_upgrade_pages_send_0_9_servers_to_the_installer(name):
    page = " ".join(read(name).split())
    assert MENU in read("scripts/installer/install-entry.sh") and MENU in page
    assert re.search(r"0\.9\.x[^.]*(server|only)", page)
    assert "Update to the latest release" not in page


def test_the_guide_names_every_published_0_9_version():
    for version in ("0.9.0", "0.9.1", "0.9.2", "0.9.3"):
        assert version in section(GUIDE, "Apply the published release")


@pytest.mark.parametrize(("name", "heading"), [
    (GUIDE, "## Apply the published release"), ("docs/release-1.0.0.md", "## Included from the 0.11.0 candidate")])
def test_automatic_deploys_are_paused_before_anything_else(name, heading):
    before = read(name).split(heading)[0]
    assert "`SPACEWORKS_DEPLOY`" in before and "`false`" in before and "skip" in before
    # The page may only say so while the workflow does it.
    assert "This server runs $installed." in read(".github/workflows/release.yml")


def test_the_fixed_role_preview_is_a_command_you_can_run():
    steps = section("docs/update-recovery.md", "Fixed-role upgrade (2026-10-16)")
    wrapper = "bash scripts/spaceworks-compose.sh bundled "
    assert f"{wrapper}stop backend worker beat live" in steps
    preview = steps[steps.index("MAKERSPACE_IMAGE_TAG="):steps.index("preview_fixed_roles")]
    assert f"{wrapper}run --rm --no-deps backend --role management python manage.py" in preview
    assert "MAKERSPACE_IMAGE_TAG" in read("scripts/spaceworks-compose.sh") and MENU in steps


def test_the_app_runs_again_before_the_installer():
    # The updater asks the running app for the newest release (r3 F2).
    steps = section("docs/update-recovery.md", "Fixed-role upgrade (2026-10-16)")
    message = "Could not validate an eligible published main release. Start the app, then retry."
    assert message in read("scripts/update.sh") and message in steps
    stop, preview, start, installer = (steps.index(text) for text in (
        "bundled stop backend", "preview_fixed_roles", "bundled up -d\n   ```", "releases/latest/download/install.sh"))
    assert stop < preview < start < installer
    for said in ("Rollback complete", "Update failed; rolling application containers back to"):
        assert said in steps and said in read("scripts/update-rollback.sh")
    assert "Update complete: " in steps and 'say "Update complete: $version."' in read("scripts/update.sh")


def test_the_copies_before_a_0_9_update_have_commands():
    steps = section(GUIDE, "Before updating")
    for command in ("cat .spaceworks-version", "cp .env ", "pg_dump -U", "cp minio:/data ", "scp -r ", "bundled stop backend"):
        assert command in steps, command
    assert steps.index("bundled stop backend") < steps.index("pg_dump -U") and "minio_data:/data" in read("docker-compose.prod.yml")
    assert "backup-now.sh" not in steps and steps.count("**You should see**") >= 2

"""A 0.9.x server gets one safe way to 1.0.0 (aud-docs-people r2 F4, F5, F6; decision 2247)."""
import re

import pytest

from tests.docs.test_people_docs import ROOT, read, section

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


# Apps with no new migration since the 0.11.0 notes, and the last one they had. A newer file needs a row in the table.
NO_NEW_MIGRATION = {"admin_api": "0001", "apiclients": "0010", "encryption": "0012", "printing": "0022",
                    "roadmap": "0001", "tenant_rls": "0001", "warranty": "0005"}


def table_faults(rows, files):
    """What the "New migrations" table says wrongly about the migration files, one line per app."""
    faults = []
    for app, names in sorted(files.items()):
        if app not in rows:
            if NO_NEW_MIGRATION.get(app) != names[-1][:4]:
                faults.append(f"{app}: no row, newest file is {names[-1]}")
            continue
        found = re.findall(r"`(\d{4}\w*)`", rows[app])
        new = [name for name in names if name[:4] >= found[0][:4]]
        right = f"`{new[0]}`" if len(new) == 1 else (
            f"`{new[0][:4]}` to `{new[-1][:4]}` ({len(new)} migrations, from `{new[0]}`)") if new else "no row"
        if rows[app] != right:
            faults.append(f"{app}: the page says {rows[app]}, the files say {right}")
    return faults + [f"{app}: no such app" for app in sorted(set(rows) - set(files))]


def test_the_migrations_table_matches_the_files():
    rows = dict(re.findall(r"^\| `(\w+)` \| (.+?) \|", section(GUIDE, "New migrations"), re.M))
    files = {}
    for path in sorted((ROOT / "backend/apps").glob("*/migrations/[0-9]*.py")):
        files.setdefault(path.parts[-3], []).append(path.stem)
    assert len(rows) > 30 and table_faults(rows, files) == []


def test_a_table_that_fell_behind_is_found():
    files = {"events": ["0084_a", "0085_b", "0086_c"], "shop": ["0003_d"], "warranty": ["0005_e"]}
    good = {"events": "`0085` to `0086` (2 migrations, from `0085_b`)", "shop": "`0003_d`"}
    assert table_faults(good, files) == []
    for app, name in (("events", "0087_new"), ("shop", "0004_new"), ("warranty", "0006_new")):
        assert len(table_faults(good, {**files, app: [*files[app], name]})) == 1
    assert len(table_faults({**good, "gone": "`0001_x`"}, files)) == 1

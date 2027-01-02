"""Guides name what this release ships, by the names on the screen (aud-docs-people r2 F8 to F12)."""
import re

from tests.docs.test_people_docs import QUICK, read, section


def test_shipped_adapter_features_are_not_listed_as_missing():
    missing = section("docs/how-to/machine-printing.md", "What is not included yet").split("The server side and")[0]
    protocol = section("docs/device-printer-protocol.md", "Machine integrations (integration schema 1; foundation only)")
    row = next(line for line in read("docs/MODULES.md").splitlines() if line.startswith("| `machines.integrations` "))
    assert not re.search(r"shelf pointer|camera|controls", missing)
    assert "deferred" not in protocol.split("**off by default**")[0] and "deferred" not in row
    assert "firmware" in missing and "firmware" in row


def test_the_first_time_guide_names_what_setup_prints_and_what_the_console_shows():
    opening, useful = (section("docs/setup-for-makerspaces.md", heading)
                       for heading in ("Step 4 — Open it", "Step 5 — Make it useful"))
    for line in ("Website:", "API:", "Control panel"):
        assert f'echo "  {line}' in read("setup.sh") and line in opening
    assert "Public catalog" not in opening and "View public page ↗" in opening
    assert "View public page ↗" in read("frontend/src/features/staff/StaffShell.tsx")
    assert "**Show public inventory**" in useful
    assert "Show public inventory" in read("frontend/src/features/staff/MakerspaceGeneralSettings.tsx")
    assert not re.search(r"3D printing|procurement", useful)


def test_the_installer_account_is_the_platform_administrator():
    assert "As Space Manager, the console opens" not in read("docs/guide/getting-started.md")


def test_the_adapter_sequence_names_the_apply_route():
    page = read("docs/device-adapters/sequences.md")
    assert "POST /api/v1/admin/printer-jobs/{id}/apply" in page and "approve route" not in page
    assert re.search(r'admin/printer-jobs/<[^>]+>/apply"', read("backend/apps/devices/urls_7b.py"))


def test_windows_has_one_set_of_numbered_steps_and_no_docker_desktop_trial():
    assert "Docker Desktop for a trial" not in read("docs/tutorials/first-makerspace.md")
    steps = section(QUICK, "Windows with WSL2")
    assert re.findall(r"^(\d)\. ", steps, re.M) == list("123456")
    assert "wsl --install" in steps and "restart of Windows" in steps and "sleep" in steps


def test_hosting_pages_name_the_overdue_invoice_setting_on_screen():
    label = "Make a space read-only when an invoice is overdue past its grace period"
    assert label in read("frontend/src/features/staff/platformSpaces/BillingSettingsSection.tsx")
    for name in ("docs/hosting/managed-spaces.md", "docs/self-hosting.md"):
        page = " ".join(read(name).split())
        assert f"**{label}**" in page and "Auto-enforce" not in page and "(Decision:" not in page, name


def test_no_how_to_sends_a_reader_to_an_export_command_that_is_not_for_a_move():
    """Decision 2294: the Self-host moves screen is the only export for a move."""
    from tests.docs.test_people_docs import ROOT
    named = [page.name for page in sorted((ROOT / "docs/how-to").glob("*.md"))
             if re.search(r"export_tenant_migration_archive|export_portable_tenant_dump", page.read_text(encoding="utf-8"))]
    assert named == []

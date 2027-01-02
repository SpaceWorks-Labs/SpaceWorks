"""The first day on a server: the last block of the installer, the tutorial and the key guides agree (aud-docs-people r3 F3 to F5)."""
from tests.docs.test_people_docs import read, section


def test_the_last_block_of_the_installer_names_the_keys():
    finish = read("scripts/installer/install-finish.sh")
    banner = finish[finish.index("is installed and running."):]
    assert "copy your 3 key files off this server today" in banner and '"Copy the keys off the server"' in banner
    assert "\n## Copy the keys off the server" in "\n" + read("docs/hosting/backups.md")


def test_the_tutorial_names_three_files_and_the_first_sign_in():
    page = read("docs/tutorials/first-makerspace.md")
    for needed in ("`age-identity.txt`", "`restore-key/identity.txt`", "`.env`", "**Set a new password**",
                   "**Update password**", "two-step sign-in", "`/mfa`"):
        assert needed in page, needed


def test_the_copy_is_confirmed_with_the_tick_box():
    label = "I copied every file to a safe place away from this server and checked each copy."
    assert label in read("frontend/src/features/staff/platformConsole/KeyCopyReminder.tsx")
    assert f"tick **{label}**" in read("docs/hosting/backups.md") and "capital letters" in read("docs/hosting/backups.md")


def test_key_rotation_downloads_the_backup_in_the_staff_console():
    page = read("docs/how-to/rotate-keys.md")
    first = page[page.index("### 1. Back up first"):page.index("### 2.")]
    assert "**Backup & restore**" in first and "**Whole platform**" in first and "/control/" not in first
    # An outside database has no `db` service, and the control panel is off by default.
    assert "User.objects.filter(is_superuser=True)" in page


def test_a_downloaded_backup_is_renamed_and_the_exact_release_comes_first():
    assert "Rename it to `archive.tar.age`" in section("docs/runbooks/restore.md", "What to do")
    page = section("docs/how-to/offsite-backups.md", "Bring a copy back to a new server")
    assert page.index("exact release that made the backup") < page.index("fetch_offsite_archive")
    assert "sh -s -- --resume" in read("docs/my-site-is-broken.md")


def test_a_space_key_is_rotated_in_the_staff_console():
    page = section("docs/how-to/rotate-keys.md", "A space's data key (superadmin)")
    assert "**Rotate the data key**" in page and "**Emergency re-key**" in page
    assert "/control/" not in page and "**Platform > Spaces**" in page.split("\n2. ")[0]

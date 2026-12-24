"""The recovery pages work for someone who has never restored a server (aud-docs-people r2 F1, F2, F3, F13)."""
import re

import pytest

from tests.docs.test_people_docs import INSTALL, QUICK, read, section

BACKUPS = "docs/hosting/backups.md"
RESTORE = "docs/runbooks/restore.md"
GATE = "docs/runbooks/recovery-gate.md"
BROKEN = "docs/my-site-is-broken.md"
RESTORE_PAGES = ["docs/backup-and-restore.md", BACKUPS, RESTORE, GATE]
START_SERVICES = "up -d --no-deps worker beat live"
COPY_KEYS = "#copy-the-keys-off-the-server"


def test_the_copy_steps_name_every_key_setup_makes():
    steps = section(BACKUPS, "Copy the keys off the server")
    assert "work/age-identity.txt" in read("setup.sh")
    for file in ("ops/work/age-identity.txt", "ops/restore-key/identity.txt", "`.env`"):
        assert file in steps, file
    # Copy, compare, store, clean up: numbered, with commands and what to expect.
    numbers = re.findall(r"^(\d)\. ", steps, re.M)
    assert len(numbers) >= 7 and numbers == list("123456789")[:len(numbers)]
    assert '"Copy the keys off the server"' in read("scripts/setup-write-environment.sh")
    assert steps.count("**You should see**") >= 3 and "scp " in steps and "sha256sum" in steps


@pytest.mark.parametrize("name", [QUICK, "docs/tutorials/first-makerspace.md", "docs/setup-for-makerspaces.md",
                                  "docs/backup-and-restore.md", "docs/how-to/offsite-backups.md", RESTORE])
def test_every_first_day_and_backup_page_sends_people_to_the_copy_steps(name):
    assert COPY_KEYS in read(name)


@pytest.mark.parametrize("name", RESTORE_PAGES)
def test_every_restore_page_says_how_to_sign_in_again(name):
    page = " ".join(read(name).split())
    assert "recover_superadmin" in page or "scripts/recover-superadmin.sh" in page
    for needed in ("Lift quarantine", START_SERVICES):
        assert needed in page, needed
    # The control panel is closed in quarantine, so nobody can acknowledge there.
    assert not re.search(r"(reviews?|acknowledges?)[^.]{0,60}(in|under) `/control/`", page)


def test_the_sign_in_steps_use_the_words_on_the_screen():
    screen = "".join(p.read_text(encoding="utf-8") for p in _recovery_screens())
    steps = section(RESTORE, "Sign in after a restore")
    for label in ("Recovery quarantine", "Staff access is paused", "Lift quarantine"):
        assert label in steps and label in screen, label
    assert "bash scripts/recover-superadmin.sh <username>" in steps


def _recovery_screens():
    from tests.docs.test_people_docs import ROOT
    return [p for p in (ROOT / "frontend" / "src").rglob("*.tsx")
            if ".test." not in p.name and "uarantine" in p.read_text(encoding="utf-8")]


@pytest.mark.parametrize("name", [*RESTORE_PAGES, "docs/how-to/offsite-backups.md"])
def test_no_page_promises_that_a_newer_release_can_restore_a_backup(name):
    # import_preflight.py compares the two builds and refuses any difference.
    assert "archive and target source builds differ" in read("backend/apps/backup/import_preflight.py")
    assert not re.search(r"\(or newer\)|same release or newer", read(name))


@pytest.mark.parametrize("name", ["docs/README.md", QUICK, "docs/guide/faq.md", GATE])
def test_the_broken_site_page_is_linked_where_people_look(name):
    assert "my-site-is-broken.md" in read(name)


def test_the_broken_site_page_starts_from_what_people_see():
    page = read(BROKEN)
    for heading in ("The page does not load", "Error 502", "Error 503, or one space answers 423",
                    "A service does not start", "The install or update stopped",
                    "The disk is full, or services keep restarting", "No email, codes, reminders or backups",
                    "You cannot sign in", "Still broken"):
        assert section(BROKEN, heading).strip()
    assert START_SERVICES in page and "docker volume prune" in page and "docker compose down -v" in page


@pytest.mark.parametrize(("message", "source"), [
    ("SpaceWorks entrypoint refused startup:", "backend/scripts/spaceworks_entrypoint.py"),
    ("live database identity could not be verified", "backend/scripts/spaceworks_entrypoint.py"),
    ("live database identity disagrees with the host marker", "backend/scripts/spaceworks_entrypoint.py"),
    ("launch capability was not granted", "backend/scripts/spaceworks_entrypoint.py"),
    ("The app did not become ready in time", "setup.sh"),
    ("Another update owns", "scripts/update-lock.sh"),
    ("Another backup, restore, verification, or update is running.", "scripts/update-lock.sh"),
    ("A release rollback is incomplete.", "scripts/update.sh"),
    ("Could not validate an eligible published main release.", "scripts/update.sh"),
    ("rollback_post_update_activity", "scripts/installer/update-rollback-state.sh"),
    ("--override-lock", "scripts/installer/update-options.sh"),
])
def test_the_broken_site_page_quotes_real_messages(message, source):
    assert message in read(BROKEN) and message in read(source)


def test_the_installer_error_table_and_the_broken_site_page_agree():
    assert "The app did not become ready in time" in section(INSTALL, "Troubleshooting")

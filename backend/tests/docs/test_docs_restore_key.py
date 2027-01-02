"""Setup makes the restore key, the containers get it, and the guides name it (aud-docs-people r2 F3; decision 2248)."""
import pytest

from tests.docs.test_people_docs import read, section


@pytest.mark.parametrize("name", ["docker-compose.yml", "docker-compose.prod.yml", "docker-compose.cloud.yml",
                                  "docker-compose.managed.yml", "docker-compose.managed-brokerless.yml"])
def test_the_restore_key_reaches_the_containers(name):
    for setting in ("TENANT_MIGRATION_AGE_RECIPIENT", "TENANT_MIGRATION_AGE_IDENTITY_FILE"):
        assert f"{setting}: ${{{setting}" in read(name), setting


@pytest.mark.parametrize("name", ["setup.sh", "scripts/update.sh"])
def test_setup_and_updates_make_the_restore_key(name):
    assert "ensure_restore_key" in read(name)
    assert "/ops/restore-key/identity.txt" in read("scripts/installer/restore-key.sh")


def test_the_guides_no_longer_ask_people_to_make_the_key():
    assert "ops/restore-key/identity.txt" in section("docs/hosting/backups.md", "Copy the keys off the server")
    restore, move = section("docs/self-hosting.md", "Restore one space"), read("docs/how-to/move-a-space.md")
    for page in (restore, move):
        assert "setup makes it" in " ".join(page.split()).lower() or "give it a restore key by themselves" in page
    assert "platform\nkey opens whole-platform archives and must stay off the server" not in restore

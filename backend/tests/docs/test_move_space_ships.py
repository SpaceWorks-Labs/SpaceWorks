"""Every release carries scripts/move-space.sh, and the hosting guide uses it (aud-docs-people r3 F1)."""
from tests.docs.test_people_docs import read, section


def test_the_release_bundle_carries_the_script():
    assert "scripts/move-space.sh" in read("scripts/install-host-bundle.sh")


def test_the_hosting_guide_uses_the_script():
    page = section("docs/self-hosting.md", "Move a space to this server (self-host move)")
    assert "bash scripts/move-space.sh key" in page and "bash scripts/move-space.sh import " in page
    assert "how-to/move-a-space.md" in page and "export_portable_tenant_dump" not in page

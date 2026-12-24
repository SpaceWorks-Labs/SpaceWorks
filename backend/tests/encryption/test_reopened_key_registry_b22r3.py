"""backend-B22-r3 F2: the audit entry for a reopened key names its space like the other key entries. DB-free."""

import pytest

from apps.tenant_migration.audit_references import AUDIT_META_REFERENCES


@pytest.mark.parametrize("action", ["created", "disabled", "reopened", "rewrapped", "rotated"])
def test_a_moved_space_knows_that_the_entry_holds_the_old_space_number(action):
    path = (f"encryption.dek_{action}", "makerspace_id")
    assert path in AUDIT_META_REFERENCES
    assert AUDIT_META_REFERENCES[path] == AUDIT_META_REFERENCES[("encryption.dek_disabled", "makerspace_id")]

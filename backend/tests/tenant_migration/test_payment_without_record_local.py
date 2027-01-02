"""backend-B08 r5 F3: an archive that lacks a payment's record says which payment and what to do. No database."""
import pytest

from apps.tenant_migration import purged_payment_subjects, semantic_finance, semantic_remap
from apps.tenant_migration.insertion_errors import PrimaryKeyMapUnavailable


def test_a_payment_without_its_record_says_which_and_what_to_do(monkeypatch):
    for module, name in ((semantic_remap, "remap_plain"), (semantic_finance, "remap_event_snapshot")):
        monkeypatch.setattr(module, name, lambda *a: None)
    monkeypatch.setattr(purged_payment_subjects, "is_purged", lambda *a: False)

    class Missing:
        def lookup(self, model, source_pk):
            raise PrimaryKeyMapUnavailable("No primary-key mapping exists.")

    source = {"id": "41", "subject_type": "event_registration", "subject_id": "9"}
    with pytest.raises(PrimaryKeyMapUnavailable, match="Payment 41 .*export it again"):
        semantic_remap.remap_semantic_references("payments.Payment", source, dict(source), Missing(), None)

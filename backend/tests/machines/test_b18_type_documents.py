"""backend-B18 F13: a refused type-document attach leaves no object behind."""
import pytest
from rest_framework.exceptions import ValidationError

from apps.machines import type_documents
from apps.machines.models import MachineTypeDocument
from tests.machines.eta_helpers import world

pytestmark = pytest.mark.django_db


def test_a_refused_type_document_leaves_no_object_and_no_row(monkeypatch):
    from apps.machines import storage
    w = world("b18-doc")
    deleted = []

    def refuse(key):
        raise ValidationError({"object_key": "Not a PDF."})

    monkeypatch.setattr(storage, "finalize_upload", lambda *a, **k: None)
    monkeypatch.setattr(storage, "validate_machine_object", refuse)
    monkeypatch.setattr(storage, "delete_object", deleted.append)
    key = storage.machine_object_key(w.space.pk, "pdf")
    with pytest.raises(ValidationError):
        type_documents.attach(w.staff, w.space, w.kind, object_key=key, title="Manual",
                              original_filename="manual.pdf", member_visible=True)
    assert key in deleted and storage.staging_key(key) in deleted
    assert not MachineTypeDocument.objects.filter(makerspace=w.space).exists()

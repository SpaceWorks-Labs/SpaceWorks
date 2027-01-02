from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import BadZipFile

import pytest
from rest_framework.exceptions import ValidationError

from apps.card_designs import photo_batch_apply, photo_batch_intake


@pytest.mark.parametrize("kind", ["member_card", "event_card"])
def test_batch_uses_the_fresh_holder_row_for_the_cutout(kind, monkeypatch):
    before = SimpleNamespace(photo_object_key="")
    after = SimpleNamespace(photo_object_key="photo")
    store = Mock(return_value=after)
    if kind == "event_card":
        monkeypatch.setattr("apps.card_designs.photos.attach_bytes", store)
    else:
        monkeypatch.setattr("apps.makerspaces.member_card_storage.replace_photo_bytes", store)
        monkeypatch.setattr("apps.card_designs.photos.resolve_requests", Mock())
    assert photo_batch_apply._attach(None, kind, before, b"photo", "temp") == (kind, after)


def test_corrupted_zip_entry_returns_the_files_validation_error():
    archive = Mock()
    archive.open.side_effect = BadZipFile()
    load = photo_batch_intake._entry_loader(archive, object())
    with pytest.raises(ValidationError) as caught:
        load()
    assert (caught.value.status_code, caught.value.get_codes()) == (400, {"files": "invalid"})

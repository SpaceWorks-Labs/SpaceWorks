from unittest.mock import Mock
from uuid import uuid4

import pytest
from rest_framework.exceptions import ValidationError

from apps.card_designs import asset_library, default_templates, templates, templates_files
from apps.card_designs.models import CardDesignAsset
from apps.card_designs.storage import StorageUnavailable
from tests.l3_local.helpers import card_space, manager


@pytest.mark.django_db
def test_stale_template_copy_cannot_reference_artwork_deleted_after_reading_it():
    space = card_space("stale-template-artwork")
    actor = manager(space)
    asset_id = uuid4()
    CardDesignAsset.objects.create(makerspace=space, asset_id=asset_id, kind="background",
                                   object_key=f"card-assets/{space.pk}/{asset_id.hex}",
                                   content_type="image/png", ready=True)
    document = default_templates.build("classic", "member_cards")
    document["front"]["background"] = {"kind": "image", "asset_id": str(asset_id)}
    template = templates._save(actor, space, "Card design", "", document, "", None, "card_template.created")
    stale_template = type(template).objects.get(pk=template.pk)
    templates.delete(actor, space, template)
    asset_library.delete_asset(actor, space, asset_id)
    with pytest.raises(ValidationError) as caught:
        templates.duplicate(actor, space, stale_template)
    assert (caught.value.status_code, caught.value.get_codes()) == (400, {"document": "invalid"})
    assert not type(stale_template).objects.filter(makerspace=space).exists()


def test_template_import_cleans_up_an_ambiguous_storage_write_failure(monkeypatch):
    monkeypatch.setattr("apps.makerspaces.limits_usage.add_storage", Mock())
    failure = StorageUnavailable()
    monkeypatch.setattr(templates_files, "put_bytes", Mock(side_effect=failure))
    delete = Mock()
    monkeypatch.setattr(templates_files, "delete_quietly", delete)
    with pytest.raises(StorageUnavailable) as caught:
        templates_files._store(object(), [("prepared-asset", b"image")])
    assert caught.value is failure
    delete.assert_called_once_with("prepared-asset")

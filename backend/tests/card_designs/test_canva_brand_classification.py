"""Card Studio (lane L4): `CardBrandKit` is classified for data export and the tenant dump, and leaves with its space."""
import pytest

from apps.card_designs.models import CardBrandKit
from apps.data_export import classification_studio
from apps.tenant_migration import catalog_studio
from tests.l3_local.helpers import card_space

LABEL = "card_designs.CardBrandKit"


def test_the_model_is_classified_with_every_concrete_field_and_no_user_fk():
    fields = set(classification_studio.FIELDS[LABEL].split())
    concrete = {field.name for field in CardBrandKit._meta.concrete_fields}
    assert fields == concrete
    assert not any(field.related_model and field.related_model._meta.label == "accounts.User"
                   for field in CardBrandKit._meta.concrete_fields)
    assert classification_studio.DATASETS[LABEL][0] == "cards/brand_kits.csv"


def test_the_tenant_dump_snapshot_and_projected_labels_include_it():
    assert LABEL in catalog_studio.PROJECTED_LABELS
    assert catalog_studio.FIELD_NAMES[LABEL] == frozenset(classification_studio.FIELDS[LABEL].split())


@pytest.mark.django_db
def test_deleting_the_space_removes_its_kit():
    space = card_space("bk-purge")
    CardBrandKit.objects.create(makerspace=space, heading_font="Outfit")
    other = card_space("bk-purge-keep")
    CardBrandKit.objects.create(makerspace=other)
    from django.db import connection, transaction

    from apps.encryption.models import PiiMakerspaceWriteFence

    # The tenant write fence is PROTECT on purpose; the purge path removes it under the scoped delete GUC first.
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("SET LOCAL app.allow_immutable_delete = 'on'")
        PiiMakerspaceWriteFence.objects.filter(makerspace=space).delete()
        space.delete()
    assert not CardBrandKit.objects.filter(makerspace_id=space.pk).exists()
    assert CardBrandKit.objects.filter(makerspace=other).exists()

import pytest

from apps.card_designs import designs, resolution
from apps.card_designs.models_numbering import CardNumberScheme
from tests.card_designs.flow_cd_world import build


@pytest.mark.django_db
def test_publish_applies_a_numbering_change_without_a_layout_change():
    world = build("card-numbering-only")
    design, _created = resolution.get_or_create(world.space, "member_cards", actor=world.sm)
    designs.publish(world.sm, design)
    scheme = CardNumberScheme.objects.create(makerspace=world.space, draft_pattern="NEW-{SEQ:4}")
    published = designs.publish(world.sm, design)
    scheme.refresh_from_db()
    assert scheme.pattern == "NEW-{SEQ:4}"
    assert scheme.published_at is not None
    assert published.published_revision == design.revision

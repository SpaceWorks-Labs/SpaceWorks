"""Line-web-02-r3 F10: a discovery card carries its start instant and the zone to show it in."""
import pytest

from apps.makerspaces.website_serving import PublicCard
from apps.makerspaces.website_views import DiscoveryCardSerializer


def test_the_card_shape_documents_start_and_zone_and_defaults_them_for_other_kinds():
    fields = DiscoveryCardSerializer().fields
    assert fields["starts_at"].allow_null and "timezone_name" in fields and "date" in fields
    card = PublicCard(title="Room", description="", url="https://x.example/r", image_url=None, date="", location="",
                      availability="", audience_label="", revision="1")
    assert (card.starts_at, card.timezone_name) == (None, "")


@pytest.mark.django_db
def test_an_event_card_returns_its_start_and_the_event_zone():
    from apps.events.website_adapter import card
    from tests.events.ticketing_helpers import event_space, open_event

    event = open_event(event_space("discovery-zone"))
    event.timezone_name = "Asia/Kolkata"
    event.save(update_fields=["timezone_name"])
    result = card(event)
    assert result.timezone_name == "Asia/Kolkata"
    assert result.starts_at and result.starts_at == result.date

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from apps.events.serializers_ticketing_public import EventTicketingPublicSerializer


def ticket(pk, **values):
    return SimpleNamespace(**{
        "pk": pk, "name": f"Ticket {pk}", "makerspace_id": 1, "purpose": "participant", "is_hidden": False,
        "sales_start_at": None, "sales_end_at": None, "tier_group": "", "audience": "public", "amount": 0,
        **values,
    })


@pytest.mark.parametrize("member", [False, True])
def test_prefetched_public_tickets_keep_hidden_types_private(member):
    event = SimpleNamespace(makerspace_id=1, show_registration_count=False,
                            public_ticket_rows=[ticket(1), ticket(2, is_hidden=True)])
    serializer = EventTicketingPublicSerializer()
    with patch.object(serializer, "_feature_flags", return_value={"tickets": True, "membership": member}):
        assert serializer.get_ticket_types(event) == [
            {"id": 1, "name": "Ticket 1", "amount": "0", "audience": "public", "spots_left": None},
        ]


def test_prefetched_public_tickets_use_the_checkout_tier_rule():
    event = SimpleNamespace(makerspace_id=1, show_registration_count=False,
                            public_ticket_rows=[ticket(1, tier_group="main"), ticket(2, tier_group="main")])
    serializer = EventTicketingPublicSerializer()
    with (
        patch.object(serializer, "_feature_flags", return_value={"tickets": True, "membership": False}),
        patch("apps.events.ticket_tiers.blocked_tiers", return_value={2}) as blocked,
    ):
        assert [row["id"] for row in serializer.get_ticket_types(event)] == [1]

    assert blocked.call_args.args == (event,)

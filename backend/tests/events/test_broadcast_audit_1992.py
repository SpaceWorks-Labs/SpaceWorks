from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from rest_framework.exceptions import PermissionDenied

from apps.events.programme import broadcast_draft, broadcast_schedule, broadcast_tallies
from apps.events.programme.broadcast_markdown import markdown_html
from apps.makerspaces.guards import feature_off


@pytest.mark.parametrize("state", ["failed", "skipped"])
def test_terminal_personal_delivery_is_not_counted_as_waiting(state):
    campaign = SimpleNamespace(pk=5, makerspace_id=2, status="sent")
    with (
        patch.object(broadcast_tallies.EventBroadcastDelivery.objects, "filter") as legacy,
        patch.object(broadcast_tallies.NotificationEnvelope.objects, "filter") as envelopes,
        patch.object(broadcast_tallies.NotificationDelivery.objects, "filter") as personal,
    ):
        legacy.return_value.values_list.return_value = []
        envelopes.return_value.values_list.return_value = [11, 12]
        personal.return_value.exclude.return_value.values_list.return_value = [(11, state)]
        result = broadcast_tallies.tallies(campaign)

    assert result["total"] == 2
    assert result[state] == 1
    assert result["waiting"] == 1


def test_scheduled_broadcast_stays_scheduled_when_a_delivery_switch_is_off():
    at = datetime(2026, 11, 1, tzinfo=UTC)
    event = SimpleNamespace(makerspace=object())
    campaign = SimpleNamespace(pk=5, event=event, created_by=object(), status="scheduled", available_at=at)
    with (
        patch.object(broadcast_schedule.EventBroadcast.objects, "filter") as broadcasts,
        patch.object(broadcast_schedule.EventBroadcast.objects, "select_for_update") as lock,
        patch.object(broadcast_schedule, "locked_event", return_value=event),
        patch.object(broadcast_schedule, "authorize", side_effect=feature_off("events.broadcasts")),
        patch.object(broadcast_schedule.timezone, "now", return_value=at),
        patch.object(broadcast_schedule, "record") as audit,
    ):
        broadcasts.return_value.first.return_value = campaign
        lock.return_value.get.return_value = campaign
        broadcast_schedule.release_due.__wrapped__(campaign.pk)

    assert campaign.status == "scheduled"
    audit.assert_not_called()


def test_markdown_keeps_emphasis_and_links_in_order():
    result = markdown_html("**Before [Read](https://example.com/news)** *after*")

    assert result == (
        '<p><strong>Before <a rel="noopener noreferrer" href="https://example.com/news">Read</a>'
        '</strong> <em>after</em></p>'
    )


def test_markdown_replaces_nul_with_the_html_replacement_character():
    assert markdown_html("before\x00after") == "<p>before\ufffdafter</p>"


def test_draft_deletion_rechecks_authority_with_the_locked_actor():
    event = SimpleNamespace(makerspace_id=2, _broadcast_actor=object())
    campaign = SimpleNamespace(pk=5, event=event)
    with (
        patch("apps.events.services_broadcasts.locked_event", return_value=event),
        patch.object(broadcast_draft.EventBroadcast.objects, "select_for_update"),
        patch.object(broadcast_draft, "get_object_or_404") as load,
        patch.object(broadcast_draft, "authorize", side_effect=PermissionDenied) as authorize,
        pytest.raises(PermissionDenied) as error,
    ):
        broadcast_draft.delete_draft.__wrapped__(campaign, object())

    authorize.assert_called_once_with(load.return_value, event._broadcast_actor)
    assert error.value.status_code == 403
    assert error.value.get_codes() == "permission_denied"
    load.return_value.delete.assert_not_called()

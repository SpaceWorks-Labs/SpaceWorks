from types import SimpleNamespace
from unittest.mock import patch

from apps.events import organizer_authority, pay_window


def test_restricted_actor_cannot_manage_an_event_through_an_organizer():
    actor = SimpleNamespace(is_authenticated=True, is_active=True, access_status="restricted")
    event = SimpleNamespace(makerspace_id=1)

    with patch.object(organizer_authority.rbac, "can", return_value=False), patch.object(
        organizer_authority.OrganizationMembership.objects, "filter",
    ) as lookup:
        assert organizer_authority.can_manage_event(actor, event) is False

    lookup.assert_not_called()


def test_expiry_rechecks_the_switch_after_discovery():
    event = SimpleNamespace(makerspace=object())
    with patch.object(pay_window, "feature_enabled", return_value=False), patch(
        "apps.events.registration_locks._lock_registration", autospec=True
    ) as lock_registration:
        command = pay_window._expire.__wrapped__.__wrapped__
        assert command(event, registration_id=1, actor=None) is False

    lock_registration.assert_not_called()


def test_expiry_of_a_removed_registration_is_a_noop():
    with patch.object(pay_window.EventRegistration.objects, "select_related") as registrations:
        registrations.return_value.filter.return_value.first.return_value = None
        assert pay_window.expire(1) is False

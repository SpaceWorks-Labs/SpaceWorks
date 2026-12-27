from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.accounts import pii_presentation
from apps.events import event_authority, services_capabilities, services_preflight
from apps.events import programme_locks, speaker_history, staff_grant_locks, staff_list_guests, staff_list_stream
from apps.events.event_permissions import MANAGE_REGISTRATIONS
from apps.events.judging import feature
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.makerspaces import resource_grant_locks


@pytest.mark.parametrize("raw_id", ["²", "9" * 4301])
def test_invalid_collection_filter_does_not_attempt_to_convert_to_an_id(raw_id):
    rows = Mock()
    with patch.object(staff_list_guests, "_lists_on", return_value=True):
        response = staff_list_guests.filter_rows(object(), rows, {"list": raw_id, "collected": "yes"})
    assert response is rows.select_related.return_value
    rows.filter.assert_not_called()


def test_stream_checks_the_guest_pii_window_again_before_reading_the_next_batch():
    event = SimpleNamespace(makerspace_id=31)
    actor = object()
    source = iter([b"first\n", b"second\n"])
    refusal = PermissionDenied({"detail": "Window closed", "code": "pii_access_required"})

    def admit(fresh, _command, *, actor, revalidate):
        revalidate(fresh)

    with (
        patch.object(staff_list_stream, "BATCH", 1),
        patch.object(services_capabilities, "admit_capabilities", side_effect=admit, autospec=True),
        patch.object(services_preflight, "fresh_actor", return_value=actor),
        patch.object(event_authority, "require"),
        patch.object(feature, "require_capability"),
        patch.object(pii_presentation, "require_pii_access", side_effect=[None, refusal]),
    ):
        batches = staff_list_stream.admitted_batches(event, actor, MANAGE_REGISTRATIONS, source)
        assert next(batches) == b"first\n"
        with pytest.raises(PermissionDenied) as error:
            next(batches)
        assert next(source) == b"second\n"
    response = workflow_exception_handler(error.value, {})
    assert response.status_code == 403
    assert response.data["code"] == "pii_access_required"


def test_fresh_authority_copy_preserves_native_session_narrowing():
    actor = SimpleNamespace(pk=31, native_device_session=True)
    locked = SimpleNamespace(pk=31)
    with (
        patch.object(staff_grant_locks, "authority_sources", return_value=(None, None, None, set())),
        patch.object(resource_grant_locks, "lock_tenant_authority", return_value=locked, autospec=True),
    ):
        assert staff_grant_locks.lock_authority(actor, object()) is locked
    assert locked.native_device_session is True


def test_programme_authority_locks_staff_membership_and_keeps_native_limits():
    from apps.events.contributions.models_roles import EventGrantEntitlement
    from apps.events.models_staff_grants import EventStaffGrant

    actor = SimpleNamespace(pk=31, native_device_session=True)
    fresh = SimpleNamespace(pk=31)
    target = SimpleNamespace(makerspace_id=23)
    links = Mock()
    links.select_for_update.return_value.order_by.return_value = ()
    with (
        patch.object(programme_locks, "assert_account_fence_held"),
        patch.object(programme_locks.User.objects, "filter") as users,
        patch.object(programme_locks, "authority_sources", return_value=(links, links, links, set())),
        patch.object(programme_locks.Organization.objects, "select_for_update") as organizations,
        patch.object(programme_locks.OrganizationMembership.objects, "select_for_update") as grants,
        patch.object(programme_locks.MakerspaceMembership.staff_tracks, "select_for_update") as staff_memberships,
        patch.object(programme_locks.MembershipAdditionalRole.objects, "select_for_update") as extra_roles,
        patch.object(programme_locks.MakerspaceRole.objects, "select_for_update") as roles,
        patch.object(EventStaffGrant.objects, "filter") as event_grants,
        patch.object(EventGrantEntitlement.objects, "select_for_update") as entitlements,
    ):
        users.return_value.first.return_value = fresh
        for manager in (organizations, grants, staff_memberships, extra_roles, roles, entitlements):
            manager.return_value.filter.return_value.order_by.return_value = ()
        event_grants.return_value.select_for_update.return_value.order_by.return_value.values_list.return_value = ()
        assert programme_locks.lock_authority(actor, target) is fresh
    staff_memberships.return_value.filter.assert_called_once_with(user_id=actor.pk, makerspace_id=target.makerspace_id)
    assert fresh.native_device_session is True


def test_speaker_history_uses_the_inherited_snapshot_with_its_occurrence_offset():
    anchor = datetime(2026, 3, 10, 12, tzinfo=UTC)
    starts_at = anchor + timedelta(days=7)
    revision = SimpleNamespace(source_anchor_start=anchor, document={
        "section_enabled": {"SCHEDULE": True},
        "sessions": [
            {"starts_at": (anchor + timedelta(hours=1)).isoformat(), "visibility": "published",
             "speakers": ["host"]},
            {"starts_at": anchor.isoformat(), "visibility": "private", "speakers": ["host"]},
        ],
    })
    page = SimpleNamespace(pk=4, released=True, series_id=5, published_revision_id=6, published_revision=revision)
    event = SimpleNamespace(starts_at=starts_at, series_id=5, series=SimpleNamespace(website_page=page))
    speaker = SimpleNamespace(event=event, section_id=7, section=SimpleNamespace(page_id=4, slug="host"))
    assert speaker_history._occurred_at(speaker) == starts_at + timedelta(hours=1)

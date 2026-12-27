from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from icalendar import Calendar
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.events import (
    series_authority, services_bulk_invites, services_calendar, services_calendar_feeds,
    services_certificate_templates, services_checkin_cards, services_images,
)
from apps.events.models import Event


def test_restricted_actor_cannot_manage_a_series_through_an_organizer():
    actor = SimpleNamespace(is_authenticated=True, is_active=True, access_status="restricted")
    with patch.object(series_authority.rbac, "can") as rbac:
        assert series_authority.can_manage_series(actor, SimpleNamespace(makerspace_id=1)) is False
    rbac.assert_not_called()


def test_offline_event_has_no_email_invitation_navigation():
    event = SimpleNamespace(is_public=True, status=Event.Status.PUBLISHED, page_state=Event.PageState.OFFLINE,
                            ends_at=datetime.now(UTC) + timedelta(hours=1))
    assert services_bulk_invites._email_navigation_available(event) is False


def test_draft_series_exception_uses_only_public_series_fields():
    instant = datetime(2026, 11, 1, tzinfo=UTC)
    series = SimpleNamespace(title="Public series", description="", location="", calendar_uid="series",
                             recurrence_timezone="UTC", duration_minutes=60, calendar_sequence=1,
                             calendar_updated_at=instant)
    event = SimpleNamespace(is_public=True, status=Event.Status.DRAFT, page_state=Event.PageState.LIVE,
                            listing=Event.Listing.LISTED, series_occurrence_key="instance:20261101T010000",
                            starts_at=instant, ends_at=instant + timedelta(hours=1), title="Draft title",
                            description="Draft details", location="Draft venue", calendar_sequence=1,
                            calendar_updated_at=instant)
    component = services_calendar._series_exception(series, event)

    assert str(component["STATUS"]) == "CANCELLED"
    assert str(component["SUMMARY"]) == "Public series"
    assert "Draft" not in component.to_ical().decode()


def test_unlisted_occurrence_exports_its_own_calendar():
    instant = datetime(2026, 11, 1, tzinfo=UTC)
    event = SimpleNamespace(is_public=True, status=Event.Status.PUBLISHED, page_state=Event.PageState.LIVE,
                            listing=Event.Listing.UNLISTED, series_id=1, series=SimpleNamespace(is_public=True),
                            starts_at=instant, ends_at=instant + timedelta(hours=1), title="Unlisted occurrence",
                            description="", location="", calendar_uid="occurrence", calendar_sequence=1,
                            calendar_updated_at=instant, series_occurrence_key="instance:20261101T000000")
    with patch.object(services_calendar, "_stage_deadlines"):
        result = Calendar.from_ical(services_calendar.render_public_event_calendar(event))

    assert str(result.walk("VEVENT")[0]["UID"]) == "event-occurrence@spaceworks"


def test_rotation_rechecks_feed_switch_after_locking_membership():
    from inspect import unwrap

    actor = SimpleNamespace(pk=2)
    membership = SimpleNamespace(pk=3, makerspace_id=4)
    space = object()
    with (
        patch.object(services_calendar_feeds, "lock_makerspace", autospec=True),
        patch.object(services_calendar_feeds.MakerspaceMembership.objects, "select_for_update") as lock,
        patch.object(services_calendar_feeds, "require_module_locked", return_value=space),
        patch.object(services_calendar_feeds, "feature_enabled", return_value=False),
        patch.object(services_calendar_feeds.MemberCalendarFeed.objects, "select_for_update") as feeds,
        pytest.raises(NotFound) as error,
    ):
        lock.return_value.filter.return_value.first.return_value = membership
        unwrap(services_calendar_feeds.issue_or_rotate_feed)(membership, actor=actor)

    assert error.value.status_code == 404
    assert error.value.detail["code"] == "feature_disabled"
    feeds.assert_not_called()


def test_promoted_artwork_retries_staging_cleanup_without_promoting_again():
    row = SimpleNamespace(promoted_at=datetime.now(UTC))
    with (
        patch.object(services_certificate_templates, "require_design"),
        patch.object(services_certificate_templates.EventCertificateArtwork.objects, "get", return_value=row),
        patch.object(services_certificate_templates.storage, "cleanup_staging") as clean,
        patch.object(services_certificate_templates.storage, "promote_bytes") as promote,
    ):
        assert services_certificate_templates.finalize_artwork(object(), 3, actor=object()) is row

    clean.assert_called_once_with(row)
    promote.assert_not_called()


def test_card_checkin_keeps_the_registration_bound_to_the_addressed_event():
    with patch("apps.events.services_checkin.mark_attended_with_event") as attend, pytest.raises(NotFound) as error:
        services_checkin_cards.check_in(SimpleNamespace(pk=1), SimpleNamespace(event_id=2), object())

    assert error.value.status_code == 404
    assert error.value.get_codes() == "not_found"
    attend.assert_not_called()


def test_cover_removal_rechecks_permission_under_the_event_lock():
    from inspect import unwrap

    event = SimpleNamespace(pk=1)
    actor, refreshed_actor = object(), object()
    with (
        patch.object(services_images, "_locked_event", return_value=event),
        patch.object(services_images, "lock_authority", return_value=refreshed_actor, autospec=True),
        patch.object(services_images, "require", side_effect=PermissionDenied) as require,
        pytest.raises(PermissionDenied) as error,
    ):
        unwrap(services_images.remove_image)(event, actor)

    require.assert_called_once_with(refreshed_actor, event, "edit_details")
    assert error.value.status_code == 403
    assert error.value.get_codes() == "permission_denied"


@pytest.mark.django_db
def test_updating_event_capacity_excludes_crew_from_participant_occupancy():
    from apps.events.models import EventRegistration
    from apps.events.services_event_details import update_event
    from tests.events.orders_helpers import ticketed_event, verified

    _, event, manager, _ = ticketed_event(capacity=2)
    for name, crew in (("participant", False), ("crew", True)):
        member = verified(name)
        EventRegistration.objects.create(event=event, member=member, name=name, email=member.email,
                                         phone="123456", status="registered", is_crew=crew)

    updated = update_event(event, actor=manager, capacity=1)

    assert updated.capacity == 1
    assert updated.registrations.filter(status="registered").count() == 2


def test_recurrence_excludes_elapsed_first_fold_when_querying_the_second_fold():
    from datetime import date, time

    from apps.events.services_recurrence import occurrences

    series = SimpleNamespace(recurrence_rule="FREQ=DAILY;COUNT=2", dtstart_local_date=date(2026, 11, 1),
                             dtstart_local_time=time(1, 45), recurrence_timezone="America/New_York",
                             duration_minutes=15, revision=1)
    rows = occurrences(series, now=datetime(2026, 11, 1, 6, 45, tzinfo=UTC))

    assert [row.starts_at for row in rows] == [datetime(2026, 11, 2, 6, 45, tzinfo=UTC)]


@pytest.mark.parametrize("history", ["order_seat", "event_deposit"])
def test_admission_cannot_reuse_a_registration_with_payment_history(history):
    from apps.events.hackathons.admission_errors import ProgrammeError
    from apps.events.services_registration_admission import _require_reusable
    from apps.payments.models import Payment

    registration = SimpleNamespace(pk=1, event=SimpleNamespace(makerspace_id=2), status="cancelled",
                                   status_before_cancel="registered", quoted_amount=0)
    if history == "order_seat":
        registration.order_seat = object()

    def charges(**filters):
        return SimpleNamespace(exists=lambda: history in filters.get("subject_type__in", ()))

    with patch.object(Payment.objects, "filter", side_effect=charges), pytest.raises(ProgrammeError) as error:
        _require_reusable(registration)

    assert error.value.status_code == 409
    assert error.value.detail["code"] == "paid_registration_retained"

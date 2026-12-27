from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.exceptions import NotFound

from apps.bookings.serializers_booking_readiness import ReadinessCheckSerializer
from apps.bookings import submission_replay


class BookingLeadTests(SimpleTestCase):
    def test_replay_conceals_a_booking_that_changed_owner(self):
        space = SimpleNamespace(pk=4)
        with (
            patch.object(submission_replay, "recorded_result", return_value={"booking_id": 8}),
            patch.object(submission_replay.Booking.objects, "filter") as bookings,
            self.assertRaises(NotFound) as raised,
        ):
            bookings.return_value.first.return_value = SimpleNamespace(member_id=21)
            submission_replay.replay_booking(space, object(), SimpleNamespace(pk=16))
        self.assertEqual((raised.exception.status_code, raised.exception.get_codes()), (404, "not_found"))
        bookings.assert_called_once_with(space=space, pk=8)

    def test_readiness_schema_accepts_and_preserves_live_machine_checks(self):
        for code in ("machine_access", "machine_time_booking"):
            with self.subTest(code=code):
                check = {"code": code, "state": "blocked", "detail": "Unavailable"}
                if code == "machine_access":
                    check["reason"] = "no_machine_access"
                serializer = ReadinessCheckSerializer(data=check)
                self.assertTrue(serializer.is_valid(), serializer.errors)
                self.assertEqual(dict(serializer.data), check)

    def test_booking_kit_picker_disallows_event_only_lines(self):
        from apps.bookings import views_equipment_picker as views

        request = SimpleNamespace(user=object())
        space = SimpleNamespace(is_active=True, makerspace=object())
        with (
            patch.object(views, "get_or_bare_404", return_value=space),
            patch.object(views.booking_authority, "can", return_value=True),
            patch.object(views, "require_module"),
            patch.object(views, "kit_page") as kit_page,
        ):
            views.BookingEquipmentKitsView().get(request, 4, 5)
        kit_page.assert_called_once_with(request, space.makerspace, allow_event_only=False)

    def test_event_confirmation_uses_locked_booking_before_cancelling(self):
        from apps.bookings import event_host_guard, services_bookings, services_schedule, services_transitions
        from apps.bookings.models import Booking

        actor = SimpleNamespace(pk=16)
        space = SimpleNamespace(makerspace=object())
        original = object()
        locked = SimpleNamespace(member_id=actor.pk, status=Booking.Status.CONFIRMED)
        with (
            patch.object(services_bookings, "_locked_booking", return_value=(space, locked)),
            patch.object(services_schedule, "member_can_cancel", return_value=True),
            patch("apps.makerspaces.guards.require_module_locked"),
            patch.object(
                event_host_guard, "require_confirmation",
                side_effect=event_host_guard.BookingHostsEvent({"kind": "reserved"}),
            ) as confirm,
            self.assertRaises(event_host_guard.BookingHostsEvent) as raised,
        ):
            services_transitions.cancel_booking.__wrapped__(
                original, actor=actor, member_cancel=True, confirm_event_room=False,
            )
        self.assertEqual((raised.exception.status_code, raised.exception.detail["code"]), (409, "booking_hosts_event"))
        confirm.assert_called_once_with(locked, actor, False)
        self.assertEqual(locked.status, Booking.Status.CONFIRMED)

    def test_busy_layers_with_the_same_stable_uid_merge(self):
        from datetime import datetime, timedelta, timezone
        from unittest.mock import MagicMock

        from apps.bookings import busy_overlay, busy_overlay_ics

        start = datetime(2099, 1, 1, tzinfo=timezone.utc)
        end = start + timedelta(hours=1)
        booking = SimpleNamespace(public_token="own-booking", space=object(), starts_at=start,
                                  ends_at=end, calendar_updated_at=start)
        rows = MagicMock()
        rows.filter.return_value.select_related.return_value.order_by.return_value.__getitem__.return_value = [booking]
        with patch.object(busy_overlay, "feed_blocks", return_value=[
            {"kind": "unavailable", "starts_at": start, "ends_at": start + timedelta(minutes=30), "since": None},
            {"kind": "unavailable", "starts_at": start, "ends_at": end, "since": None},
        ]):
            event, = busy_overlay_ics.busy_components(rows)
        self.assertEqual(str(event["UID"]), f"busy-own-booking-unavailable-{int(start.timestamp())}@spaceworks")
        self.assertEqual(event["DTEND"].dt, end)

    def test_tagout_readiness_opt_in_uses_the_live_admission_guard(self):
        from datetime import datetime, timezone

        from django.test import override_settings

        from apps.bookings import admission, admission_readiness
        from apps.machines.tagout import MachineTaggedOut

        start = datetime(2099, 1, 1, tzinfo=timezone.utc)
        space = SimpleNamespace(machine_id=7)
        for enabled in (False, True):
            with (
                self.subTest(enabled=enabled),
                override_settings(BOOKING_READINESS_TAGOUT_CHECK=enabled),
                patch.object(admission_readiness, "_time_booking", return_value=None),
                patch.object(admission_readiness, "_room_outage", return_value=None),
                patch.object(admission_readiness, "_machine", return_value=None),
                patch.object(admission_readiness, "_machine_access", return_value=None),
                patch.object(admission, "_refuse_machine_tagged_out",
                             side_effect=MachineTaggedOut(SimpleNamespace(started_at=start))) as refuse,
            ):
                output = admission_readiness.readiness(space, member=None, starts_at=start, ends_at=start, actor=None)
                self.assertEqual(output["ready"], not enabled)
                self.assertEqual([check["code"] for check in output["checks"]], ["machine_tagged_out"] if enabled else [])
                self.assertEqual(refuse.call_count, int(enabled))

    def test_invalid_gallery_upload_uses_the_resource_locked_cleanup(self):
        from rest_framework.exceptions import ValidationError
        from apps.bookings import views_gallery

        space = SimpleNamespace(makerspace_id=4)
        request = SimpleNamespace(user=object(), data={"object_key": "spaces/4/5/images/photo.png", "caption": ""})
        with (
            patch.object(views_gallery.booking_authority, "get_space", return_value=space),
            patch.object(views_gallery.storage, "is_owned_object_key", return_value=True),
            patch.object(views_gallery.storage, "has_allowed_extension", return_value=True),
            patch.object(views_gallery.storage, "public_image_key_in_use", return_value=False),
            patch.object(views_gallery.storage, "finalize_upload", return_value=SimpleNamespace(status="missing")),
            patch.object(views_gallery.storage, "finalize_error_message", return_value="Missing upload."),
            patch.object(views_gallery, "cleanup_unattached_space_image") as cleanup,
            self.assertRaises(ValidationError) as raised,
        ):
            views_gallery.SpacePhotoListView().post(request, 5)
        self.assertEqual((raised.exception.status_code, raised.exception.get_codes()),
                         (400, {"object_key": "invalid"}))
        cleanup.assert_called_once_with(space, object_key=request.data["object_key"], storage=views_gallery.storage)

    def test_strict_linked_machine_type_refuses_different_type_before_writes(self):
        from django.test import override_settings
        from rest_framework.exceptions import ValidationError

        from apps.bookings import services_spaces

        space = SimpleNamespace(pk=3, makerspace_id=4)
        locked = SimpleNamespace(machine_id=12, machine=SimpleNamespace(machine_type_id=6), makerspace=object(),
                                 is_active=True)
        with (
            override_settings(BOOKING_REQUIRE_LINKED_MACHINE_TYPE=True),
            patch.object(services_spaces, "lock_domain_parent", autospec=True) as lock,
            patch.object(services_spaces, "_machine_type", return_value=SimpleNamespace(pk=7)),
            patch("apps.bookings.booking_authority.require"),
            patch("apps.bookings.booking_authority.can_manage_grants", return_value=True),
            patch.object(services_spaces, "require_no_live_bookings") as no_bookings,
            self.assertRaises(ValidationError) as raised,
        ):
            lock.return_value.get.return_value = locked
            services_spaces.update_space.__wrapped__(space, actor=object(), audit_service=object(), machine_type=7)
        self.assertEqual((raised.exception.status_code, raised.exception.get_codes()),
                         (400, {"machine_type": "invalid"}))
        no_bookings.assert_not_called()

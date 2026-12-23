"""backend-B10, database-free: every report declares its unit scope, and the small guards of the lane."""
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from rest_framework.exceptions import PermissionDenied

from apps.makerspaces import member_unit_scope
from apps.operations import live_slots, tasks_report_schedules
from apps.operations.report_registry import REPORT_DEFINITIONS, TOMBSTONED_REPORT_KEYS
from apps.operations.report_unit_scope import (
    NARROWED_KINDS, NO_PEOPLE_REPORT_KEYS, SPACE_ONLY_REPORT_KEYS, require_report_unit_scope,
)


class ReportWalkTests(SimpleTestCase):
    def test_every_report_declares_exactly_one_unit_scope(self):
        keys = {d.key for d in REPORT_DEFINITIONS}
        self.assertFalse(NO_PEOPLE_REPORT_KEYS & SPACE_ONLY_REPORT_KEYS)
        self.assertLessEqual(NO_PEOPLE_REPORT_KEYS | SPACE_ONLY_REPORT_KEYS, keys | TOMBSTONED_REPORT_KEYS)
        for definition in REPORT_DEFINITIONS:
            with self.subTest(report=definition.key):
                self.assertIn(definition.scope_kind, NARROWED_KINDS | {"no_people", "space"},
                              "declare what this report shows a unit-limited reader (report_unit_scope)")
                declared = NO_PEOPLE_REPORT_KEYS | SPACE_ONLY_REPORT_KEYS
                self.assertEqual(definition.scope_kind in NARROWED_KINDS, definition.key not in declared)

    def test_a_limited_reader_is_refused_every_report_that_cannot_be_narrowed(self):
        with patch.object(member_unit_scope, "_is_narrowed", return_value=True):
            for definition in REPORT_DEFINITIONS:
                with self.subTest(report=definition.key):
                    if definition.scope_kind != "space":
                        require_report_unit_scope(object(), definition, 1)
                        continue
                    with self.assertRaises(PermissionDenied) as refused:
                        require_report_unit_scope(object(), definition, 1)
                    self.assertEqual(refused.exception.detail["code"], "unit_scope_forbids")


class TransferLineTests(SimpleTestCase):
    def test_a_unit_line_takes_no_other_quantity(self):
        from apps.operations.serializers import StockTransferLineInputSerializer

        self.assertFalse(StockTransferLineInputSerializer(data={"asset_id": 7, "quantity": 5}).is_valid())
        self.assertTrue(StockTransferLineInputSerializer(data={"asset_id": 7}).is_valid())


class LiveSlotTests(SimpleTestCase):
    @override_settings(LIVE_MAX_STREAMS_PER_USER=2, LIVE_MAX_STREAMS=3)
    def test_one_account_and_the_process_are_capped_and_slots_come_back(self):
        held = [live_slots.acquire(1), live_slots.acquire(1)]
        try:
            self.assertIsNone(live_slots.acquire(1))
            held.append(live_slots.acquire(2))
            self.assertIsNone(live_slots.acquire(3))
            never_read = live_slots.Held((frame for frame in ()), held.pop())
            never_read.close()
            never_read.close()
            held.append(live_slots.acquire(3))
            self.assertIsNotNone(held[-1])
        finally:
            for release in held:
                release()
        self.assertEqual(live_slots.open_streams(), 0)


class ScheduleTickTests(SimpleTestCase):
    def test_a_broken_export_sweep_does_not_skip_the_schedules(self):
        with patch("apps.operations.report_export_jobs.sweep_export_jobs", side_effect=RuntimeError("boom")), \
             patch.object(tasks_report_schedules, "run_report_schedules", return_value=3) as schedules:
            self.assertEqual(tasks_report_schedules.run_report_schedules_task.run(), 3)
        schedules.assert_called_once()

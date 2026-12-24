"""backend-B09-r3 F7, database-free: a limited reader gets no download for a file built before the limit."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from django.utils import timezone

from apps.operations import serializers_report_schedules as serializers


class DeliveryReachTests(SimpleTestCase):
    def _url(self, *, narrowed, changed):
        schedule = SimpleNamespace(makerspace_id=4, created_by_id=7, report_key="loans")
        delivery = SimpleNamespace(object_key="reports/4/x.csv", schedule=schedule,
                                   expires_at=timezone.now() + timedelta(days=1), created_at=timezone.now())
        request = SimpleNamespace(user=SimpleNamespace(pk=7))
        with patch("apps.makerspaces.member_unit_scope.allowed_user_ids", return_value={7} if narrowed else None), \
                patch("apps.makerspaces.models_member_units.StaffUnitScope.objects") as units, \
                patch("apps.groupings.models.StaffGroupingScope.objects") as groups, \
                patch.object(serializers, "signed_download_url", return_value="https://file"):
            units.filter.return_value.exists.return_value = changed
            groups.filter.return_value.exists.return_value = False
            return serializers.ReportDeliverySerializer(context={"request": request}).get_download_url(delivery)

    def test_a_reader_limited_after_the_build_gets_no_url(self):
        self.assertIsNone(self._url(narrowed=True, changed=True))

    def test_a_file_built_under_the_current_limit_is_served(self):
        self.assertEqual(self._url(narrowed=True, changed=False), "https://file")

    def test_whole_space_staff_are_unchanged(self):
        self.assertEqual(self._url(narrowed=False, changed=True), "https://file")

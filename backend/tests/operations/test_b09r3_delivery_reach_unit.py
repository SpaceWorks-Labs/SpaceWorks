"""backend-B09-r4, database-free: a limited reader gets only a file built with the reach they have now."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from django.utils import timezone

from apps.operations import report_schedule_reach as reach
from apps.operations import serializers_report_schedules as serializers


class DeliveryReachTests(SimpleTestCase):
    def _url(self, *, units, recorded):
        delivery = SimpleNamespace(object_key="reports/4/x.csv", reach=recorded, created_at=timezone.now(),
                                   expires_at=timezone.now() + timedelta(days=1),
                                   schedule=SimpleNamespace(makerspace_id=4, report_key="loans",
                                                            makerspace=SimpleNamespace(timezone="UTC")))
        request = SimpleNamespace(user=SimpleNamespace(pk=7))
        with patch("apps.makerspaces.member_unit_scope.unit_paths_for", return_value=units), \
                patch("apps.groupings.scope.rules_for", return_value=None), \
                patch.object(serializers, "signed_download_url", return_value="https://file"):
            return serializers.ReportDeliverySerializer(context={"request": request}).get_download_url(delivery)

    def _digest(self, units):
        with patch("apps.makerspaces.member_unit_scope.unit_paths_for", return_value=units), \
                patch("apps.groupings.scope.rules_for", return_value=None):
            return reach.member_reach(None, 4, "view_reports")

    def test_a_limited_reader_gets_a_file_built_with_their_reach_only(self):
        self.assertEqual(self._url(units=["/N/"], recorded=self._digest(["/N/"])), "https://file")
        self.assertIsNone(self._url(units=["/N/"], recorded=self._digest(None)))  # limit set after the build
        self.assertIsNone(self._url(units=["/N/"], recorded=self._digest(["/N/", "/S/"])))  # a value removed

    def test_a_file_with_no_record_is_withheld_from_limited_readers_only(self):
        self.assertIsNone(self._url(units=["/N/"], recorded=""))
        self.assertEqual(self._url(units=None, recorded=""), "https://file")

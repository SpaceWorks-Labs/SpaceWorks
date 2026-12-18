from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase

from apps.evidence.services_upload import upload_maximum
from apps.operations import report_rollups


class EvidenceLeadTests(SimpleTestCase):
    def test_optional_upload_with_no_storage_budget_skips_both_usage_reads(self):
        with (
            patch("apps.makerspaces.limits_uploads.check_upload_size"),
            patch("apps.makerspaces.limits_uploads.upload_cap", return_value=None),
            patch("apps.makerspaces.limits.resource_limit", return_value=None),
            patch("apps.makerspaces.limits_usage._storage") as combined,
            patch("apps.managed_hosting.extra_quotas.extra_used") as evidence,
        ):
            self.assertEqual(upload_maximum(SimpleNamespace(pk=3), None), settings.EVIDENCE_MAX_BYTES)
        combined.assert_not_called()
        evidence.assert_not_called()

    def test_finalized_evidence_bucket_counts_expired_metadata_as_expired(self):
        with (
            patch.object(report_rollups.EvidencePhoto.objects, "filter") as filter_photos,
            patch.object(report_rollups, "_attached_ids", return_value={}),
            patch.object(report_rollups, "_append_revision", return_value=1) as append,
            patch.object(report_rollups.audit, "record"),
        ):
            filter_photos.return_value.values.return_value.annotate.return_value = [
                {"evidence_type": "issue", "created": 3, "expired": 2, "bytes": 120},
            ]
            start = datetime(2026, 12, 1, tzinfo=timezone.utc)
            changed = report_rollups._finalize_bucket(SimpleNamespace(id=3), start, start + timedelta(days=1), None)
        self.assertEqual(changed, len(report_rollups.METRICS))
        metrics = {attempt.args[1]: attempt.args[6] for attempt in append.call_args_list}
        self.assertEqual((metrics["object_live_count"], metrics["object_expired_count"]), (1, 2))

    def test_expiry_release_failure_does_not_stop_the_next_evidence_claim(self):
        from unittest.mock import MagicMock

        from django.db import DatabaseError

        from apps.evidence import services_retention as retention

        window = MagicMock()
        queryset = window.candidates.return_value
        queryset.values_list.return_value.__getitem__.return_value = [10, 11]
        claims = [SimpleNamespace(object_key=f"evidence/{pk}", makerspace_id=3, evidence_id=pk) for pk in (10, 11)]
        summary = {"photos_eligible": 0, "photos_claimed": 0, "photos_failed": 0}
        with (
            patch.object(retention, "object_candidates", return_value=(object(), None, None)),
            patch.object(retention, "_claim", side_effect=claims) as claim,
            patch.object(retention, "_release", side_effect=DatabaseError("release unavailable")),
            patch.object(retention.storage, "object_size", side_effect=OSError("storage unavailable")),
            patch.object(retention.logger, "warning"),
        ):
            retention._sweep_makerspace(SimpleNamespace(pk=3), now=object(), run_id=object(),
                                       batch_size=2, summary=summary, window=window)
        self.assertEqual(claim.call_count, 2)
        self.assertEqual(summary, {"photos_eligible": 2, "photos_claimed": 2, "photos_failed": 2})
        window.finish_page.assert_called_once_with(3, [10, 11], False)

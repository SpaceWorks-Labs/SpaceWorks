"""backend-B09 F4, database-free: the streamed audit trail keeps the reader's language and every row."""
from unittest.mock import patch

from django.test import SimpleTestCase

SPACE = 4


class AuditDownloadStreamTests(SimpleTestCase):
    def test_streamed_rows_are_built_in_the_readers_language(self):
        from django.utils import translation

        from apps.operations.report_download import _in_language

        def rows():
            for _ in range(2):
                yield translation.get_language()

        with translation.override("en"):
            streamed = _in_language(rows(), "de")
        with translation.override("en"):
            self.assertEqual(list(streamed), ["de", "de"])
            self.assertEqual(translation.get_language(), "en")

    def test_streamed_audit_trail_is_not_capped(self):
        from apps.audit.models import AuditLog
        from apps.operations import reports_audit

        # Unsaved real entries, so the real row builder and reading session run.
        entries = [AuditLog(action="inventory.updated", target_type="product", target_id=str(number), meta={})
                   for number in (1, 2, 3)]
        with patch.object(reports_audit, "AuditLog") as model, \
             patch.object(reports_audit, "MAX_AUDIT_EXPORT_ROWS", 2):
            rows = model.objects.filter.return_value.select_related.return_value.order_by.return_value
            rows.filter.return_value.iterator.return_value = iter(entries)
            result = reports_audit.build_audit_trail(SPACE, stream=True)
            self.assertEqual([record["target_id"] for record in result.records], ["1", "2", "3"])

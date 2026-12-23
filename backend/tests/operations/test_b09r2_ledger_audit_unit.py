"""backend-B09-r2 F5, database-free: downloading the personal ledger writes an audit row."""
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.operations import views_ledger


class LedgerDownloadAuditTests(SimpleTestCase):
    def _download(self, makerspace_id, rows):
        request = SimpleNamespace(user=SimpleNamespace(pk=1, username="lead", get_full_name=lambda: ""),
                                  query_params={})
        with patch.object(views_ledger.ledger, "ledger_export_rows", return_value=rows), \
                patch.object(views_ledger, "actor_label", return_value="lead"), \
                patch.object(views_ledger, "record_ledger_download") as record:
            views_ledger._ledger_export_response(makerspace_id, request, "ledger")
        return record.call_args.args

    def test_one_space_and_all_spaces_files_are_recorded(self):
        rows = [["source", "makerspace_id"], ["reviewed", 6], ["direct", 4], ["direct", 6]]
        self.assertEqual(self._download(4, rows)[1:3], ([4], "csv"))
        self.assertEqual(self._download(None, rows)[1], [4, 6])

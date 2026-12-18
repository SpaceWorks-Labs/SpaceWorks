from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from rest_framework.exceptions import PermissionDenied

from apps.payments.views_accounting_export import AccountingJournalExportView
from apps.payments.views_ledger import LedgerEntryListView


class FinanceViewTests(TestCase):
    def test_journal_refuses_delegated_credentials_for_both_outputs(self):
        for output in ("preview", "csv"):
            with self.subTest(output=output), patch(
                "apps.payments.views_accounting_export.action_space"
            ), patch("apps.payments.views_accounting_export.journal.build_journal") as build:
                request = SimpleNamespace(api_client=object(), query_params={"output": output})

                with self.assertRaises(PermissionDenied) as raised:
                    AccountingJournalExportView().get(request, makerspace_id=123)

                self.assertEqual(raised.exception.status_code, 403)
                self.assertEqual(raised.exception.detail["code"], "full_session_required")
                build.assert_not_called()

    def test_invalid_numeric_event_filters_cannot_return_other_entries(self):
        for event in ("²", "9223372036854775808", "1" * 5000):
            with self.subTest(event=event[:20]), patch(
                "apps.payments.views_ledger.finance_space", return_value=(object(), object())
            ), patch("apps.payments.views_ledger.ledger_entries.scoped_entries") as scoped, patch(
                "apps.payments.views_ledger.StaffListPagination"
            ) as pagination:
                rows = scoped.return_value.select_related.return_value
                pager = pagination.return_value
                pager.paginate_queryset.return_value = []
                request = SimpleNamespace(user=object(), query_params={"event": event})
                view = LedgerEntryListView()

                view.get(request, makerspace_id=123)

                rows.filter.assert_not_called()
                pager.paginate_queryset.assert_called_once_with(rows.none.return_value, request, view=view)
                pager.get_paginated_response.assert_called_once_with([])

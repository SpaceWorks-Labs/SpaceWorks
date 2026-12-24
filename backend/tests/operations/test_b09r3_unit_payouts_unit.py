"""backend-B09-r3 F3, database-free: a unit's finance totals count the unit's own payouts."""
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.payments import finance_rows

SPACE = SimpleNamespace(pk=4)


class UnitPayoutTests(SimpleTestCase):
    def _run(self, payer_ids):
        with patch("apps.operations.reports_finance_sources.finance_sources", return_value=[]), \
                patch("apps.payments.models.Payment.objects"), \
                patch("apps.events.orders_finance.subject_event_ids", return_value={}), \
                patch.object(finance_rows, "_machine_types", return_value={}), \
                patch.object(finance_rows, "_session_types", return_value={}), \
                patch.object(finance_rows, "_ledger_rows", return_value=iter(())) as ledger, \
                patch.object(finance_rows, "_payout_rows", return_value=iter(("payout",))) as payouts:
            rows = list(finance_rows.money_rows(SPACE, None, payer_ids=payer_ids))
        return rows, ledger, payouts

    def test_a_limited_reader_gets_their_members_payouts_and_no_ledger_entries(self):
        rows, ledger, payouts = self._run({5})
        self.assertEqual(rows, ["payout"])
        self.assertEqual(payouts.call_args.kwargs, {"owner_ids": {5}})
        ledger.assert_not_called()

    def test_the_payout_rows_are_filtered_by_owner(self):
        with patch("apps.payments.event_payouts.payout_models.EventPayoutEntry.objects") as entries:
            base = entries.filter.return_value
            base.filter.return_value.select_related.return_value.iterator.return_value = []
            self.assertEqual(list(finance_rows._payout_rows(SPACE, None, owner_ids={5})), [])
        base.filter.assert_called_once_with(obligation__owner_member_id__in={5})

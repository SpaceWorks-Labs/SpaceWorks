"""backend-B09-r2 F3, database-free: finance screens keep a unit-limited reader to their unit's money."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase
from rest_framework.exceptions import PermissionDenied

from apps.operations import area_overview_finance
from apps.payments import accounting_export, l5_gates, reports_finance_ledger

SPACE = SimpleNamespace(pk=4)
ACTOR = SimpleNamespace(pk=7)


class FinanceUnitTests(SimpleTestCase):
    def test_summary_and_event_rows_count_only_in_unit_payers_and_drop_the_budget(self):
        view = SimpleNamespace(sees=lambda *args: True)
        with patch("apps.payments.unit_payer_scope.payer_user_ids", return_value={5}), \
                patch("apps.payments.finance_scope.finance_view", return_value=view), \
                patch.object(reports_finance_ledger, "money_rows", return_value=[]) as rows, \
                patch("apps.payments.models_event_budget.effective_budgets", return_value={(1, "inr"): 100}) as budgets, \
                patch("apps.payments.event_pass_attribution.attribute_pass_rows", side_effect=lambda s, r: list(r)), \
                patch("apps.events.models.Event.objects"):
            self.assertEqual(reports_finance_ledger.event_finance(SPACE, None, ACTOR, 1), [])
        self.assertEqual(rows.call_args.kwargs, {"payer_ids": {5}})
        budgets.assert_not_called()

    def test_area_overview_owed_figures_are_narrowed(self):
        narrowed = MagicMock()
        narrowed.values_list.return_value = []
        with patch("apps.payments.unit_payer_scope.narrow_payments", return_value=narrowed) as narrow, \
                patch("apps.payments.models.Payment.objects"), \
                patch("apps.events.orders_finance.subject_event_ids", return_value={}), \
                patch.object(area_overview_finance, "_machine_ids", return_value={}):
            self.assertEqual(list(area_overview_finance._owed_rows(SPACE, SimpleNamespace(), ACTOR)), [])
        self.assertEqual(narrow.call_args.args[1:], (ACTOR, 4, "view_finance"))

    def test_the_journal_takes_the_payer_limit(self):
        with patch.object(accounting_export, "codes_for", return_value={}), \
                patch.object(accounting_export, "date_window", return_value=(None, None)), \
                patch.object(accounting_export, "money_rows", return_value=[]) as rows:
            accounting_export.build_journal(SPACE, None, None, payer_ids={5})
        self.assertEqual(rows.call_args.kwargs, {"payer_ids": {5}})

    def test_space_records_are_refused_to_a_limited_reader(self):
        request = SimpleNamespace(user=ACTOR)
        with patch.object(l5_gates, "finance_space", return_value=(SPACE, "view")), \
                patch("apps.makerspaces.member_unit_scope.allowed_user_ids", return_value={5}):
            with self.assertRaises(PermissionDenied) as refused:
                l5_gates.space_finance(request, 4)
        self.assertEqual(refused.exception.detail["code"], "unit_scope_forbids")

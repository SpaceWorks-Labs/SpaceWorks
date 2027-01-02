"""backend-B09-r3 F1, database-free: one event's linked finance keeps a unit-limited reader to their unit."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from apps.payments import event_linked_finance as linked

SPACE, EVENT = SimpleNamespace(pk=4), SimpleNamespace(pk=1)


class LinkedFinanceUnitTests(SimpleTestCase):
    def _sections(self, members):
        payments, claims, obligations = MagicMock(), MagicMock(), MagicMock()
        view = SimpleNamespace(sees=lambda *args: True)
        with patch("apps.payments.unit_payer_scope.payer_user_ids", return_value=members), \
                patch.object(linked, "payer_user_ids", return_value=members, create=True), \
                patch.object(linked.rbac, "can", return_value=True), \
                patch("apps.payments.finance_scope.finance_view", return_value=view), \
                patch("apps.events.models_booking_decision.EventBookingDecision.objects"), \
                patch.object(linked, "module_enabled", return_value=True), \
                patch.object(linked, "feature_enabled", return_value=False), \
                patch.object(linked, "_full_session", return_value=True), \
                patch.object(linked, "event_charge_payments", return_value=payments), \
                patch.object(linked, "charge_totals", return_value=[]), \
                patch("apps.payments.availability.charge_tracking_enabled", return_value=True), \
                patch.object(linked, "_venue_fee", return_value={"venue": 1}), \
                patch.object(linked, "_booking_room_charge", return_value={"room": 1}), \
                patch("apps.event_reimbursements.claim_models.ReimbursementClaim.objects") as claim_rows, \
                patch("apps.payments.event_payouts.payout_models.EventPayoutEntry.objects"), \
                patch("apps.payments.event_payouts.obligation_models.EventPayoutObligation.objects") as owed:
            claim_rows.filter.return_value = claims
            owed.filter.return_value = obligations
            sections = linked.linked_finance(SimpleNamespace(user=object()), SPACE, EVENT)
        return sections, payments, claims, obligations

    def test_a_limited_reader_gets_their_units_rows_and_no_whole_event_fee(self):
        sections, payments, claims, obligations = self._sections({5})
        payments.filter.assert_called_once_with(member_id__in={5})
        claims.filter.assert_any_call(member_id__in={5})
        obligations.filter.assert_called_once_with(owner_member_id__in={5})
        self.assertEqual(set(sections), {"registration_charges", "reimbursements", "payouts"})

    def test_a_whole_space_reader_is_unchanged(self):
        sections, payments, _, obligations = self._sections(None)
        payments.filter.assert_not_called()
        obligations.filter.assert_not_called()
        self.assertEqual(set(sections), {"registration_charges", "venue_fee", "booking_room_charge",
                                         "reimbursements", "payouts"})

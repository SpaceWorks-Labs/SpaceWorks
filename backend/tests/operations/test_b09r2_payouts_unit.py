"""backend-B09-r2 F7, database-free: a unit-limited finance reader reaches only their unit's payouts."""
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.operations.requests_hub import sources_money
from apps.payments.event_payouts import http, unit_scope
from apps.payments.event_payouts.errors import PayoutError

REQUEST = SimpleNamespace(user=SimpleNamespace(pk=7))


class PayoutUnitTests(SimpleTestCase):
    def test_an_out_of_unit_obligation_reads_as_missing_to_staff_but_not_to_its_owner(self):
        row = SimpleNamespace(makerspace=object(), makerspace_id=4, owner_member_id=9)
        with patch.object(http, "get_object_or_404", return_value=row), patch.object(http, "authorize"), \
                patch.object(http, "assert_write_allowed", autospec=True), patch.object(http.EventPayoutObligation, "objects"), \
                patch.object(unit_scope, "allowed_user_ids", return_value={5}):
            with self.assertRaises(PayoutError) as refused:
                http.obligation(REQUEST, "x", makerspace_id=4)
            self.assertEqual(refused.exception.status_code, 404)
            self.assertIs(http.obligation(REQUEST, "x", owner=True), row)

    def test_the_hub_narrows_payouts(self):
        with patch.object(sources_money.rbac, "scope_by_action"), \
                patch("apps.payments.models.EventPayoutObligation.objects"), \
                patch.object(unit_scope, "narrow") as narrow:
            sources_money._payouts(REQUEST.user, SimpleNamespace(pk=4), None)
        self.assertEqual(narrow.call_args.args[1:], (REQUEST.user, 4))

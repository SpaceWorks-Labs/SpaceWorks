"""backend-B09-r2 F1, database-free: lending history needs a PII window and keeps to the reader's unit."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase

from apps.accounts.models import User
from apps.accounts.pii_presentation import MASK
from apps.admin_api import views_lending_history as views


class LendingHistoryTests(SimpleTestCase):
    def _get(self, viewer):
        item = SimpleNamespace(id=1, request_id=31, issued_quantity=1, request=SimpleNamespace(
            makerspace_id=4, requester=User(pk=9), requester_id=9, requester_name="Asha Rao",
            issued_at=None, issued_by=None, accepted_by=None))
        rows = MagicMock()
        rows.__getitem__.return_value = [item]
        rows.count.return_value = 1
        request = SimpleNamespace(user=viewer, query_params={})
        with patch.object(views, "gate_local_action", return_value=SimpleNamespace(id=2, makerspace_id=4)), \
                patch.object(views.HardwareRequestItem, "objects"), \
                patch.object(views, "narrow_user_queryset", return_value=rows) as narrow, \
                patch("apps.accounts.pii_presentation._scopes", return_value=(frozenset(), frozenset())):
            data = views.InventoryLendingHistoryView().get(request, 2).data
        return data, narrow

    def test_superadmin_without_a_window_gets_no_name_and_the_loans_are_unit_narrowed(self):
        viewer = User(pk=1, username="platform", is_superuser=True, is_staff=True, is_active=True,
                      account_kind="platform", access_status="active")
        data, narrow = self._get(viewer)
        self.assertEqual(data["last_borrower"]["username"], MASK)
        self.assertEqual([row["username"] for row in data["recent"]], [MASK])
        self.assertEqual(narrow.call_args.args[1:4], (viewer, 4, "request__requester_id"))

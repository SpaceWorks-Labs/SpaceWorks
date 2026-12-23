"""backend-B09 F1, database-free: the ledger and accountability builders mask a superadmin without a window."""
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from apps.accounts.models import User
from apps.accounts.pii_presentation import MASK
from apps.operations import accountability, ledger_units, ledger_visibility
from apps.operations.ledger_query import ordered_queryset

SPACE = 4


def _superadmin():
    return User(pk=1, username="platform", is_superuser=True, is_staff=True, is_active=True,
                role=User.Role.SUPERADMIN,
                account_kind="platform", access_status="active")


def _scopes(*spaces):
    return patch("apps.accounts.pii_presentation._scopes", return_value=(frozenset(spaces), frozenset()))


class LedgerHolderTests(SimpleTestCase):
    def _labels(self, viewer):
        row = SimpleNamespace(id=31, makerspace_id=SPACE, requester=User(pk=9), requester_name="Asha Rao")
        with patch.object(ledger_units.HardwareRequest, "objects") as objects:
            objects.filter.return_value.select_related.return_value = [row]
            return ledger_units._request_holder_map([31], viewer)

    def test_holder_is_masked_until_a_window_is_open(self):
        with _scopes():
            self.assertEqual(self._labels(_superadmin()), {31: MASK})
        with _scopes(SPACE):
            self.assertEqual(self._labels(_superadmin()), {31: "Asha Rao"})
        self.assertEqual(self._labels(User(pk=2)), {31: "Asha Rao"})

    @override_settings(PII_ENCRYPTION_ENABLED=False)
    def test_search_and_sort_only_reach_borrowers_the_viewer_may_see(self):
        filters = {"search": "asha", "sort": "holder"}
        with patch.object(ledger_visibility, "active_grants") as grants:
            grants.return_value.values_list.return_value = [(77, None), (None, 88)]
            limited = str(ordered_queryset(SPACE, filters=filters, viewer=_superadmin()).query)
        with patch.object(ledger_visibility, "narrow_user_queryset", side_effect=lambda rows, *a: rows):
            staff = str(ordered_queryset(SPACE, filters=filters, viewer=User(pk=2)).query)
        for text in ('"requester_id" IN (88)', '"makerspace_id" IN (77)'):
            self.assertIn(text, limited)
            self.assertNotIn(text, staff)


class AccountabilityMaskingTests(SimpleTestCase):
    def _data(self, viewer):
        def person():
            return [{"requester_id": 9, "username": "asha", "restriction_reason": "Broke the scope"}], False

        with patch.object(accountability, "anonymous_requester_ids", return_value=[]), \
             patch.object(accountability, "_anonymous_accountability", return_value={}), \
             patch.object(accountability, "_overdue_loans", return_value=([], False)), \
             patch.object(accountability, "_problem_reports", return_value=([], False)), \
             patch.object(accountability, "_repeat_offenders", side_effect=lambda *a, **k: person()), \
             patch.object(accountability, "_restricted_requesters", side_effect=lambda *a, **k: person()):
            return accountability.accountability_data(SPACE, viewer=viewer)

    def test_username_and_reason_are_masked_until_a_window_is_open(self):
        with _scopes():
            data = self._data(_superadmin())
        for row in (*data["repeat_offenders"], *data["restrictions"]):
            self.assertEqual((row["username"], row["restriction_reason"]), (MASK, MASK))
        with _scopes(SPACE):
            self.assertEqual(self._data(_superadmin())["restrictions"][0]["username"], "asha")

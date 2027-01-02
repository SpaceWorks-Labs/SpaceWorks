from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.maintenance import reminders, views_shared


class MaintenanceLeadTests(SimpleTestCase):
    def test_invalid_occurrence_keys_are_rejected_before_querying(self):
        with patch.object(reminders, "schedules") as schedules:
            for subject in ("", "banana:2026-12-01", "3:2026-02-31", "3:20261201", "9" * 40 + ":2026-12-01"):
                with self.subTest(subject=subject):
                    self.assertIsNone(reminders._reminder_schedule(object(), subject))
        schedules.assert_not_called()

    def test_authorized_document_resolution_uses_one_scoped_object_lookup(self):
        document = SimpleNamespace(log=SimpleNamespace(machine=SimpleNamespace(makerspace=object())))
        with (
            patch.object(views_shared.access, "scope_machines_for_actor", return_value=object()),
            patch.object(views_shared.rbac, "scope_by_makerspace") as scope,
            patch.object(views_shared, "get_object_or_404", return_value=document) as get,
            patch.object(views_shared, "require_capability"),
            patch.object(views_shared, "require_machine_access"),
        ):
            self.assertIs(views_shared.resolve_document(object(), 12), document)
        get.assert_called_once()
        scope.return_value.filter.return_value.exists.assert_not_called()

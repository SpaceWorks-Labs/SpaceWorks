from contextlib import nullcontext
from unittest.mock import patch

from django.db import DatabaseError
from django.test import SimpleTestCase

from apps.inventory.models import InventoryProduct
from apps.procurement import auto_drafts


class ProcurementLeadTests(SimpleTestCase):
    def test_auto_draft_survives_a_database_fault_during_failure_reporting(self):
        with (
            patch.object(auto_drafts.transaction, "atomic", return_value=nullcontext()),
            patch.object(InventoryProduct.objects, "values_list") as load,
            patch.object(InventoryProduct.objects, "select_related", side_effect=DatabaseError("audit unavailable")),
            patch.object(auto_drafts.logger, "exception") as log,
        ):
            load.return_value.get.side_effect = DatabaseError("draft lookup unavailable")
            self.assertIsNone(auto_drafts.draft_for_product(14))
        self.assertEqual(log.call_count, 2)

    def test_upload_keys_pin_purchase_and_warranty_even_after_disabling_the_setting(self):
        from types import SimpleNamespace

        from django.test import override_settings
        from rest_framework.exceptions import ValidationError

        from apps.procurement import storage as procurement
        from apps.procurement.models import ToBuyReceipt
        from apps.warranty import storage as warranty

        parent = SimpleNamespace(pk=5, makerspace_id=3)
        another = SimpleNamespace(pk=6, makerspace_id=3)
        with override_settings(BOUND_DOCUMENT_UPLOAD_KEYS=True):
            key = procurement.receipt_object_key(3, "pdf", item_id=parent.pk)
            document = warranty.warranty_object_key(3, "pdf", warranty_id=parent.pk)
        with (
            override_settings(BOUND_DOCUMENT_UPLOAD_KEYS=False),
            patch.object(ToBuyReceipt.objects, "filter") as receipts,
        ):
            receipts.return_value.exists.return_value = False
            procurement.assert_receipt_object_key_for_item(parent, key)
            warranty.assert_warranty_object_key_for_warranty(parent, document)
            for check, issued_key in ((procurement.assert_receipt_object_key_for_item, key),
                                      (warranty.assert_warranty_object_key_for_warranty, document)):
                with self.subTest(check=check), self.assertRaises(ValidationError) as raised:
                    check(another, issued_key)
                self.assertEqual((raised.exception.status_code, raised.exception.get_codes()),
                                 (400, {"object_key": "invalid"}))
            receipts.assert_called_once_with(object_key=key)

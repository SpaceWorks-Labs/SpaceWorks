"""Permanent abandoned-upload receipts: all identity columns and DELETE.

Use a plain QuerySet to reach PostgreSQL through the ORM: the receipt's public
manager rejects mutations in Python before a database trigger can be tested.
"""
from datetime import timedelta

import pytest
from django.db import DatabaseError, connection, transaction
from django.db.models import QuerySet
from django.test import TestCase
from django.utils import timezone

from apps.core.db import sqlstate
from apps.evidence.models import EvidencePhoto
from apps.evidence.retention_models import EvidenceAbandonedUploadReceipt as Receipt, RECONCILIATION_FIELDS
from tests.accounts.account_factories import make_staff
from tests.census.test_database_census_D11 import altered
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

pytestmark = [pytest.mark.area_audit, pytest.mark.area_evidence_uploads]
EXEMPTIONS = {
    "next_reconcile_at": "Reconciler reschedules repeated deletion of the permanently reserved object key.",
    "last_reconciled_at": "Reconciler records the most recent completed attempt without changing receipt identity.",
    "last_error": "Reconciler records a retry error without changing receipt identity.",
    "updated_at": "Reconciliation bookkeeping timestamp is mutable; created_at remains immutable.",
    "storage_identity:verified_one_way_binding":
        "0008 permits empty -> verified private-bucket identity under the exact receipt-ID GUC; bare GUC is insufficient.",
}
MUTABLE = frozenset(key for key in EXEMPTIONS if ":" not in key)
IDENTITY = tuple(field for field in Receipt._meta.concrete_fields if field.name not in MUTABLE)


def query(pk):
    return QuerySet(model=Receipt, using=connection.alias).filter(pk=pk)


class TestPermanentReceipt(TestCase):
    @classmethod
    def setUpTestData(cls):
        assert connection.vendor == "postgresql"
        space = live_space("d11-receipt", MODULE_KEYS)
        actor = make_staff(space, username="d11-receipt-manager", access_status="active")
        photo = EvidencePhoto.objects.create(makerspace=space, uploaded_by=actor,
            evidence_type="issue", object_key="evidence/d11/permanent", consumption_state="unconsumed")
        cls.receipt = Receipt.objects.create(source_makerspace_id_snapshot=space.pk,
            evidence_id_snapshot=photo.pk, object_key=photo.object_key, next_reconcile_at=timezone.now())

    def test_all_fields_are_classified_and_only_reconciliation_fields_are_mutable(self):
        assert MUTABLE == RECONCILIATION_FIELDS
        assert {field.name for field in IDENTITY} | MUTABLE == {field.name for field in Receipt._meta.concrete_fields}
        assert all(reason.strip() and "\n" not in reason for reason in EXEMPTIONS.values())
        with connection.cursor() as cursor:
            cursor.execute("""SELECT t.tgtype, t.tgenabled FROM pg_trigger t
                JOIN pg_proc p ON p.oid=t.tgfoid
                WHERE t.tgrelid=%s::regclass AND NOT t.tgisinternal
                  AND p.proname='evidence_receipt_guard'""", [Receipt._meta.db_table])
            assert set(cursor.fetchall()) == {(7, "O"), (11, "O"), (19, "O")}  # Separate INSERT/DELETE/UPDATE guards

    def mutate(self, transport, field=None, *, purge=False):
        before = query(self.receipt.pk).values().get()
        expected = ("abandoned-upload receipt identity is immutable" if field is not None else
                    "abandoned-upload receipts are permanent: DELETE not allowed")
        with self.assertRaises(DatabaseError) as caught, transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('app.allow_immutable_delete', %s, true)", ["on" if purge else "off"])
                # Even a forged binding flag needs recent private-storage verification.
                cursor.execute("SELECT set_config('app.evidence_receipt_bind_id', %s, true)", [str(self.receipt.pk)])
                if field is None:
                    if transport == "orm":
                        query(self.receipt.pk).delete()
                    else:
                        cursor.execute("DELETE FROM evidence_evidenceabandoneduploadreceipt WHERE id=%s", [self.receipt.pk])
                else:
                    value = altered(field, getattr(self.receipt, field.attname))
                    if transport == "orm":
                        query(self.receipt.pk).update(**{field.attname: value})
                    else:
                        quote = connection.ops.quote_name
                        cursor.execute(f"UPDATE {quote(Receipt._meta.db_table)} SET {quote(field.column)}=%s WHERE id=%s",
                            [field.get_db_prep_save(value, connection), self.receipt.pk])
        assert sqlstate(caught.exception) == "P0001"
        assert str(caught.exception).splitlines()[0] == expected
        assert query(self.receipt.pk).values().get() == before

    def test_reconciliation_changes_only_the_documented_columns(self):
        for name in sorted(MUTABLE):
            before = query(self.receipt.pk).values().get()
            value = "retry" if name == "last_error" else timezone.now() + timedelta(days=1)
            assert query(self.receipt.pk).update(**{name: value}) == 1
            assert query(self.receipt.pk).values().get() == {**before, name: value}


def identity_case(transport, field):
    def test(self):
        self.mutate(transport, field)
    return test


def delete_case(transport, purge):
    def test(self):
        self.mutate(transport, purge=purge)
    return test


for _transport in ("sql", "orm"):
    for _field in IDENTITY:
        setattr(TestPermanentReceipt, f"test_{_transport}_{_field.name}", identity_case(_transport, _field))
    for _purge in (False, True):
        setattr(TestPermanentReceipt, f"test_{_transport}_delete_purge_{_purge}", delete_case(_transport, _purge))

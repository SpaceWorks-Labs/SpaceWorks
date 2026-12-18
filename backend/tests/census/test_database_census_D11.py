"""All columns of the evidence/history trigger tables, both SQL and ORM.

Django TestCase builds immutable subjects once for this class. Generated methods
give each discovered column/transport its own failure, without fixture rebuilds
or migration rewinds. No trigger, role, RLS or application guard is disabled.
"""
from datetime import date, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from django.apps import apps
from django.db import DatabaseError, connection, transaction
from django.db.models import BinaryField, JSONField
from django.test import TestCase

from apps.audit.models import (
    AuditBatch, AuditBatchLeaf, AuditLog, AuditSigningKey,
    AuditSigningKeyRotation, AuditSigningKeyRotationEvent,
    AuditVerificationRun, AuditVerificationRunEvent,
)
from apps.audit.services import record
from apps.boxes.models import Box, BoxScan, QrCode, QrScanEvent
from apps.core.db import sqlstate
from apps.evidence.models import EvidencePhoto
from tests.accounts.account_factories import make_staff
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

pytestmark = [pytest.mark.area_audit, pytest.mark.area_evidence_uploads, pytest.mark.area_scanner]
MODELS = (AuditLog, AuditBatch, AuditBatchLeaf, AuditSigningKeyRotation,
          AuditSigningKeyRotationEvent, AuditVerificationRun, AuditVerificationRunEvent,
          EvidencePhoto, BoxScan, QrScanEvent)
GUARDS = {"audit_reject_mutation", "evidence_reject_mutation", "boxscan_reject_mutation",
          "boxes_qrscanevent_reject_mutation"}
MODEL_EXEMPTIONS = {
    "audit.AuditMacKey": "Rotating MAC-key configuration, rather than an audit-history row.",
    "audit.AuditSigningKey": "Lifecycle columns change under audit_signing_key_lifecycle_guard; rotation history is tested.",
    "evidence.EvidenceUploadFinalization": "Mutable upload coordination is stored separately from immutable photo metadata.",
    "evidence.EvidenceRetentionPolicy": "Mutable policy is written by the separately audited retention-policy API.",
    "evidence.EvidenceObjectRetentionState": "Mutable retention lease/retry state never updates its EvidencePhoto row.",
    "evidence.EvidenceAbandonedUploadReceipt": "Permanent receipt identity has its own partial-mutation census in test_receipts_census_D11.py.",
    "boxes.Box": "Container metadata changes through scoped, audited management operations; BoxScan is immutable.",
    "boxes.QrCode": "QR bindings and revocation are mutable domain state; QrScanEvent is immutable.",
}
EXEMPTIONS = {
    "evidence.consumption_state:UPDATE":
        "Only legacy_unknown/unconsumed -> consumed may change; all other columns must remain identical.",
    "immutable:authorized_tenant_purge:DELETE":
        "Whole-tenant purge explicitly authorizes deletion using app.allow_immutable_delete; ordinary sessions cannot.",
    "evidence:authorized_abandoned_cleanup:DELETE":
        "Exact-ID authorization plus a permanent matching receipt permits only unattached unconsumed presigns.",
}


def altered(field, value):
    if isinstance(field, JSONField):
        return {"forged": "D11"}
    if isinstance(field, BinaryField):
        return b"x" * 32
    if isinstance(value, UUID) or field.get_internal_type() == "UUIDField":
        return uuid4()
    if field.is_relation:
        return int(value or 0) + 100000
    if isinstance(value, bool):
        return not value
    if isinstance(value, (int, float)):
        return value + 1
    if isinstance(value, (datetime, date)):
        return value + timedelta(days=1)
    if value is None and "Integer" in field.get_internal_type():
        return 1
    if value is None and field.get_internal_type() in {"DateTimeField", "DateField"}:
        from django.utils import timezone
        return timezone.now() if field.get_internal_type() == "DateTimeField" else timezone.now().date()
    return "forged" if value != "forged" else "different"


class TestDatabaseImmutability(TestCase):
    @classmethod
    def setUpTestData(cls):
        assert connection.vendor == "postgresql", "D11 requires the production PostgreSQL triggers"
        space = live_space("d11-immutable", MODULE_KEYS)
        actor = make_staff(space, username="d11-immutable-manager", access_status="active")
        box = Box.objects.create(makerspace=space, label="D11")
        qr = QrCode.objects.create(makerspace=space, target_type="box", target_id=box.pk)
        cls.saved = {
            AuditLog: record(actor, "qr.box_created", makerspace=space, target=box),
            EvidencePhoto: EvidencePhoto.objects.create(makerspace=space, evidence_type="issue",
                object_key="evidence/d11/immutable", uploaded_by=actor, consumption_state="consumed"),
            BoxScan: BoxScan.objects.create(makerspace=space, box=box, actor=actor, context="issue"),
            QrScanEvent: QrScanEvent.objects.create(makerspace=space, qr_code=qr, actor=actor, context="issue"),
        }
        batch = AuditBatch.objects.create(makerspace=space, batch_seq=1, leaf_count=1,
            merkle_root=bytes(32), signature=bytes(64), signer_fingerprint="a" * 64)
        # Keep the primary AuditLog unreferenced so ORM DELETE reaches its DB
        # trigger rather than the separate batch leaf's PROTECT relationship.
        leaf_log = record(actor, "qr.box_created", makerspace=space, target=box)
        leaf = AuditBatchLeaf.objects.create(batch=batch, audit_log=leaf_log, leaf_position=0)
        keys = [AuditSigningKey.objects.create(makerspace=space, public_key=bytes(32),
            fingerprint=str(version) * 64, version=version, is_active=False,
            activation_signature=bytes(64)) for version in (1, 2)]
        rotation = AuditSigningKeyRotation.objects.create(makerspace=space, old_key=keys[0], new_key=keys[1],
            old_fingerprint=keys[0].fingerprint, new_fingerprint=keys[1].fingerprint, old_version=1, new_version=2,
            last_old_batch_seq=1, last_old_batch_root=bytes(32), payload={},
            old_signature=bytes(64), new_signature=bytes(64))
        rotation_event = AuditSigningKeyRotationEvent.objects.create(rotation=rotation, state="PREPARED")
        run = AuditVerificationRun.objects.create(makerspace=space, snapshot_max_id=leaf_log.pk,
                                                  filter_fingerprint="f" * 64)
        run_event = AuditVerificationRunEvent.objects.create(run=run, state="QUEUED", attempt=0)
        cls.saved.update({AuditBatch: batch, AuditBatchLeaf: leaf, AuditSigningKeyRotation: rotation,
            AuditSigningKeyRotationEvent: rotation_event, AuditVerificationRun: run,
            AuditVerificationRunEvent: run_event})

    def test_model_and_live_trigger_inventory_matches_saved_cases(self):
        # Enumerate every domain model, including models with no Python mutation
        # override. An unfamiliar new table must be tested or explicitly explained.
        discovered = {model._meta.label for model in apps.get_models()
                      if model._meta.app_label in {"audit", "evidence", "boxes"}}
        tested = {model._meta.label for model in MODELS}
        assert tested.isdisjoint(MODEL_EXEMPTIONS)
        assert discovered == tested | set(MODEL_EXEMPTIONS)
        with connection.cursor() as cursor:
            cursor.execute("""SELECT c.relname, t.tgtype, t.tgenabled FROM pg_trigger t
                JOIN pg_class c ON c.oid=t.tgrelid
                JOIN pg_namespace n ON n.oid=c.relnamespace
                JOIN pg_proc p ON p.oid=t.tgfoid
                WHERE NOT t.tgisinternal AND n.nspname=current_schema()
                  AND p.proname = ANY(%s)""", [sorted(GUARDS)])
            actual = set(cursor.fetchall())
        # tgtype = ROW | BEFORE | UPDATE(16) or DELETE(8).
        assert actual == {(model._meta.db_table, verb, "O") for model in MODELS for verb in (19, 11)}
        assert set(self.saved) == set(MODELS)
        assert all(isinstance(reason, str) and reason.strip() and "\n" not in reason
                   for reason in (*EXEMPTIONS.values(), *MODEL_EXEMPTIONS.values()))

    def reject(self, model, transport, field=None):
        row = self.saved[model]
        before = {item: list(item.objects.order_by("pk").values()) for item in MODELS}
        verb = "UPDATE" if field is not None else "DELETE"
        quote = connection.ops.quote_name
        with self.assertRaises(DatabaseError) as caught:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL app.allow_immutable_delete = 'off'")
                    cursor.execute("SET LOCAL app.evidence_abandoned_delete_id = ''")
                    if transport == "orm":
                        query = model.objects.filter(pk=row.pk)
                        if field is not None:
                            query.update(**{field.attname: altered(field, getattr(row, field.attname))})
                        else:
                            query.delete()
                    elif field is not None:
                        value = field.get_db_prep_save(altered(field, getattr(row, field.attname)), connection)
                        cursor.execute(f"UPDATE {quote(model._meta.db_table)} SET {quote(field.column)}=%s "
                                       f"WHERE {quote(model._meta.pk.column)}=%s", [value, row.pk])
                    else:
                        cursor.execute(f"DELETE FROM {quote(model._meta.db_table)} "
                                       f"WHERE {quote(model._meta.pk.column)}=%s", [row.pk])
        assert sqlstate(caught.exception) == "P0001"
        assert str(caught.exception).splitlines()[0] == f"append-only/immutable table: {verb} not allowed"
        assert {item: list(item.objects.order_by("pk").values()) for item in MODELS} == before

    def test_only_bare_forward_consumption_update_is_allowed(self):
        photo = self.saved[EvidencePhoto]
        for initial in ("legacy_unknown", "unconsumed"):
            row = EvidencePhoto.objects.create(makerspace=photo.makerspace, uploaded_by=photo.uploaded_by,
                evidence_type="issue", object_key="evidence/d11/" + initial, consumption_state=initial)
            before = EvidencePhoto.objects.filter(pk=row.pk).values().get()
            assert EvidencePhoto.objects.filter(pk=row.pk).update(consumption_state="consumed") == 1
            assert EvidencePhoto.objects.filter(pk=row.pk).values().get() == {**before, "consumption_state": "consumed"}
            for state in (initial, "consumed"):
                with self.assertRaises(DatabaseError) as caught, transaction.atomic():
                    EvidencePhoto.objects.filter(pk=row.pk).update(consumption_state=state)
                assert sqlstate(caught.exception) == "P0001"
                assert str(caught.exception).splitlines()[0] == "append-only/immutable table: UPDATE not allowed"
                assert EvidencePhoto.objects.filter(pk=row.pk).values().get() == {**before, "consumption_state": "consumed"}

    def test_forward_marker_cannot_smuggle_other_column_updates(self):
        photo = self.saved[EvidencePhoto]
        for initial in ("legacy_unknown", "unconsumed"):
            row = EvidencePhoto.objects.create(makerspace=photo.makerspace, uploaded_by=photo.uploaded_by,
                evidence_type="issue", object_key="evidence/d11/coupled/" + initial, consumption_state=initial)
            before = EvidencePhoto.objects.filter(pk=row.pk).values().get()
            for field in EvidencePhoto._meta.concrete_fields:
                if field.name == "consumption_state":
                    continue
                with self.assertRaises(DatabaseError) as caught, transaction.atomic():
                    EvidencePhoto.objects.filter(pk=row.pk).update(consumption_state="consumed",
                        **{field.attname: altered(field, getattr(row, field.attname))})
                assert sqlstate(caught.exception) == "P0001"
                assert str(caught.exception).splitlines()[0] == "append-only/immutable table: UPDATE not allowed"
                assert EvidencePhoto.objects.filter(pk=row.pk).values().get() == before

    def test_legacy_and_unconsumed_photos_also_reject_delete(self):
        photo = self.saved[EvidencePhoto]
        for state in ("legacy_unknown", "unconsumed"):
            row = EvidencePhoto.objects.create(makerspace=photo.makerspace, uploaded_by=photo.uploaded_by,
                evidence_type="issue", object_key="evidence/d11/delete/" + state, consumption_state=state)
            before = EvidencePhoto.objects.filter(pk=row.pk).values().get()
            for transport in ("sql", "orm"):
                with self.assertRaises(DatabaseError) as caught, transaction.atomic():
                    if transport == "orm":
                        EvidencePhoto.objects.filter(pk=row.pk).delete()
                    else:
                        with connection.cursor() as cursor:
                            cursor.execute("DELETE FROM evidence_evidencephoto WHERE id=%s", [row.pk])
                assert sqlstate(caught.exception) == "P0001"
                assert str(caught.exception).splitlines()[0] == "append-only/immutable table: DELETE not allowed"
                assert EvidencePhoto.objects.filter(pk=row.pk).values().get() == before


def mutation_case(model, transport, field):
    def test(self):
        self.reject(model, transport, field)
    return test


for _model in MODELS:
    for _transport in ("sql", "orm"):
        for _field in (*_model._meta.concrete_fields, None):
            _name = _field.name if _field is not None else "delete"
            setattr(TestDatabaseImmutability, f"test_{_model._meta.model_name}_{_transport}_{_name}",
                    mutation_case(_model, _transport, _field))

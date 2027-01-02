from contextlib import ExitStack
from inspect import isgenerator
from unittest.mock import Mock

import pytest
from django.db import OperationalError

from apps.audit import services as audit
from apps.data_export import reference_provenance, runner
from apps.data_export.closure_refs import ClosureReferenceProjector
from apps.data_export.runner_queries import is_statement_timeout
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.payments.models import DonorTaxDetail
from apps.warranty.models import Warranty, WarrantyDocument
from tests.data_export.portable_helpers import archive_files, csv_rows, make_job, make_space, make_user
from tests.encryption.conftest import enabled_encryption
from tests.events.prize_world_cx11a_a2 import prize
from tests.events.test_prize_switch_session_order_cx11a import prepared_world


@pytest.mark.django_db(transaction=True)
def test_readable_archive_omits_donor_and_prize_claim_private_fields(settings):
    with enabled_encryption(), ExitStack() as preparation:
        settings.ACCOUNT_SAVED_DETAILS_ENABLED = True
        settings.ACCOUNT_PII_KEY_BROKER = "local"
        settings.ACCOUNT_PII_MASTER_KEY = settings.PII_MASTER_KEY
        settings.ACCOUNT_PII_MASTER_KEY_PREVIOUS = ""
        space, _, _, rows = prepared_world(False, preparation)
        _, _, claim = prize(rows, claim=True)
        donor = DonorTaxDetail.objects.create(makerspace=space, pan="FGHIJ5678K", address="42 Maker Street")
        files, _, _ = archive_files(make_job(space, rows["role"].member, fidelity="REDACTED"))

    donor_row, = csv_rows(files, "finance/donor_tax_details.csv")
    claim_row, = csv_rows(files, "events/programme/HackathonPrizeClaim.csv")
    assert (donor_row["id"], donor_row["address"]) == (str(donor.pk), "42 Maker Street")
    assert (claim_row["id"], claim_row["method"]) == (str(claim.pk), "upi")
    assert "pan" not in donor_row
    assert {"pan", "details"}.isdisjoint(claim_row)
    assert all(secret not in contents for contents in files.values()
               for secret in (b"FGHIJ5678K", b"ABCDE1234F", b"winner@bank"))


def _warranty_documents(space, count):
    product = InventoryProduct.objects.create(makerspace=space, name="Drill", tracking_mode="individual")
    documents = []
    for index in range(count):
        asset = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag=f"DRILL-{index}")
        warranty = Warranty.objects.create(makerspace=space, asset=asset)
        documents.append(WarrantyDocument.objects.create(
            warranty=warranty, object_key=f"warranty/{space.pk}/{index}.pdf",
            original_filename=f"{index}.pdf", content_type="application/pdf", size_bytes=32,
        ))
    return documents


@pytest.mark.django_db(transaction=True)
def test_portable_export_streams_pages_through_closure_and_audit_lookups(monkeypatch):
    space, actor = make_space("export-pages"), make_user("export-pages")
    documents = _warranty_documents(space, 7)
    logs = [audit.record(actor, "export.page_fixture", makerspace=space, target=document.warranty.asset)
            for document in documents]
    write_dataset = runner.write_dataset
    closure = ClosureReferenceProjector._closure
    clean_targets = reference_provenance.cleaned_evidence_targets
    audit_pages, closure_sizes = [], []

    def check_writer(path, dataset, pages, **kwargs):
        if dataset.model in {"audit.AuditLog", "warranty.WarrantyDocument"}:
            assert isgenerator(pages)
        return write_dataset(path, dataset, pages, **kwargs)

    def check_closure(projector, label, ids):
        if label == "inventory.InventoryAsset" and ids:
            closure_sizes.append(len(ids))
        return closure(projector, label, ids)

    def check_audit(makerspace_id, rows):
        assert 0 < len(rows) <= 2
        audit_pages.extend(row.pk for row in rows if row.action == "export.page_fixture")
        return clean_targets(makerspace_id, rows)

    monkeypatch.setattr(runner, "write_dataset", check_writer)
    monkeypatch.setattr(ClosureReferenceProjector, "_closure", check_closure)
    monkeypatch.setattr(reference_provenance, "cleaned_evidence_targets", check_audit)
    files, _, manifest = archive_files(make_job(space, actor))

    assert closure_sizes and max(closure_sizes) == 2
    assert audit_pages == [log.pk for log in logs]
    assert [int(row["id"]) for row in csv_rows(files, "warranty/documents.csv")] == [doc.pk for doc in documents]
    assert manifest["row_counts"]["warranty/documents.csv"] == 7


@pytest.mark.django_db
def test_warranty_documents_check_asset_closure_in_two_queries(django_assert_num_queries):
    space = make_space("warranty-closure-pages")
    rows = _warranty_documents(space, 20)
    write_record = Mock()
    projector = ClosureReferenceProjector(space.pk, write_record)

    with django_assert_num_queries(2):
        projector.prepare_rows("warranty.WarrantyDocument", rows)
    write_record.assert_not_called()


class LockTimeout(Exception):
    pgcode = "55P03"


def test_wrapped_lock_timeout_matches_sqlstate():
    error = OperationalError("Export query cancelled")
    error.__cause__ = LockTimeout()
    assert is_statement_timeout(error) is True


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("fidelity", ["REDACTED", "PORTABLE"])
def test_archive_reports_wrapped_lock_timeout_as_deadline(monkeypatch, fidelity):
    job = make_job(make_space("export-lock-timeout"), make_user("export-lock-timeout"),
                   fidelity=fidelity, attach_approval=False)
    paths = []

    def timed_out(dataset, *_args):
        paths.append(dataset.path)
        raise OperationalError("Export query cancelled") from LockTimeout()

    monkeypatch.setattr(runner, "_read_dataset", timed_out)
    with pytest.raises(runner.ExportDeadlineExceeded) as caught:
        runner.build_archive(job)
    assert (caught.value.dataset, caught.value.rows_completed) == (paths[0], 0)
    assert isinstance(caught.value.__cause__, OperationalError)

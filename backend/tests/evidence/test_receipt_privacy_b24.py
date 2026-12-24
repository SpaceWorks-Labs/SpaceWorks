"""backend-B24 F2 and R84 (decision 2209): finance receipts are read through finance only and never expire."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.evidence.models import EvidenceObjectRetentionState, EvidencePhoto, EvidenceUploadFinalization
from apps.evidence.retention_policy import eligible_objects
from apps.evidence.serializers import EvidenceUrlRequestSerializer
from apps.evidence.views import EvidenceDetailView
from apps.payments import ledger_api
from apps.payments.models import LedgerEntry
from tests.handout_roles import make_handout_member
from tests.l5_local.helpers import client, setup
from tests.test_evidence import authenticated_client, detail_url


def _receipt(space, manager, key="evidence/b24/receipt.pdf"):
    return EvidencePhoto.objects.create(makerspace=space, uploaded_by=manager, evidence_type="receipt",
                                        object_key=key, content_type="application/pdf")


def _entry(monkeypatch, space, manager, photo):
    monkeypatch.setattr("apps.evidence.storage.finalize_upload",
                        lambda *_: SimpleNamespace(size=4, content_type="application/pdf"))
    return ledger_api.record_expense(
        makerspace=space, domain="inventory", machine_type=None, amount="40", currency="INR", method="cash",
        reference="bill-9", receipt=photo, source_kind="procurement.to_buy", source_id="9", actor=manager)


def test_the_generic_upload_refuses_a_receipt_and_still_takes_issue_photos():
    data = {"evidence_type": "receipt", "content_type": "image/png", "size": 10}
    refused = EvidenceUrlRequestSerializer(data=data)
    assert not refused.is_valid() and list(refused.errors) == ["evidence_type"]
    for kind in ("issue", "return"):
        assert EvidenceUrlRequestSerializer(data={**data, "evidence_type": kind}).is_valid()


def test_the_generic_reader_leaves_receipts_out_and_retention_skips_ledger_receipts():
    assert "NOT" in str(EvidenceDetailView.queryset.query) and "= receipt" in str(EvidenceDetailView.queryset.query)
    assert LedgerEntry._meta.db_table in str(eligible_objects(1, timezone.now()).query)


@pytest.mark.django_db
def test_upload_rights_alone_never_open_a_finance_receipt(monkeypatch):
    space, manager, _ = setup("b24-receipt-read")
    handover = make_handout_member("b24-receipt-handover", space)
    photo = _receipt(space, manager)
    entry = _entry(monkeypatch, space, manager, photo)
    monkeypatch.setattr("apps.evidence.views.presigned_get_url", lambda *_: pytest.fail("no link may be signed"))
    assert authenticated_client(handover).get(detail_url(photo)).status_code == 404
    monkeypatch.setattr("apps.evidence.storage.presigned_get_url", lambda *a, **k: "https://files.example.test/r")
    path = f"/api/v1/admin/makerspace/{space.pk}/finance/entries/{entry.pk}/receipt-url"
    assert client(manager).get(path).json() == {"url": "https://files.example.test/r"}


@pytest.mark.django_db
@pytest.mark.parametrize("voided", [False, True])
def test_a_ledger_receipt_is_never_an_expiry_candidate(monkeypatch, voided):
    space, manager, _ = setup("b24-receipt-expiry")
    attached, loose = _receipt(space, manager), _receipt(space, manager, "evidence/b24/loose.pdf")
    entry = _entry(monkeypatch, space, manager, attached)
    if voided:
        ledger_api.void(entry, manager, "Wrong bill")
    found = eligible_objects(space.pk, timezone.now() + timedelta(days=1)).values_list("pk", flat=True)
    assert list(found) == [loose.pk]


@pytest.mark.django_db
def test_a_receipt_that_already_expired_answers_410(monkeypatch):
    space, manager, _ = setup("b24-receipt-gone")
    photo = _receipt(space, manager)
    entry = _entry(monkeypatch, space, manager, photo)
    gone_at = timezone.now()
    EvidenceObjectRetentionState.objects.create(evidence=photo, status="expired", object_expired_at=gone_at)
    monkeypatch.setattr("apps.evidence.storage.presigned_get_url", lambda *a, **k: pytest.fail("the file is gone"))
    reply = client(manager).get(f"/api/v1/admin/makerspace/{space.pk}/finance/entries/{entry.pk}/receipt-url")
    assert (reply.status_code, reply.json()["code"]) == (410, "evidence_expired")
    assert reply.json()["object_expired_at"]


@pytest.mark.django_db
@pytest.mark.parametrize("where,size,status", [("", 4, 200), ("staging/", 4, 200), ("staging/", 5, 409), (None, 4, 410)])
def test_a_receipt_left_expiring_is_served_from_wherever_it_is(monkeypatch, where, size, status):
    """backend-B24-r3 F2, r4 L2: a staging file is served only when it is proven to be the accepted receipt."""
    space, manager, _ = setup("b24-receipt-stuck")
    photo = _receipt(space, manager)
    entry = _entry(monkeypatch, space, manager, photo)
    EvidenceObjectRetentionState.objects.create(evidence=photo, status="expiring")
    there = None if where is None else where + photo.object_key
    EvidenceUploadFinalization.objects.update_or_create(evidence=photo, defaults={"status": "finalized", "size_bytes": 4})
    monkeypatch.setattr("apps.evidence.storage.object_head", lambda key: {
        "ContentLength": size, "LastModified": timezone.now() - timedelta(hours=1)} if key == there else None)
    monkeypatch.setattr("apps.evidence.storage.object_exists", lambda key: key == there)
    monkeypatch.setattr("apps.evidence.storage.presigned_get_url", lambda key, **_: f"https://files.example.test/{key}")
    reply = client(manager).get(f"/api/v1/admin/makerspace/{space.pk}/finance/entries/{entry.pk}/receipt-url")
    assert reply.status_code == status
    if status == 200:
        assert reply.json()["url"].endswith("/" + there)

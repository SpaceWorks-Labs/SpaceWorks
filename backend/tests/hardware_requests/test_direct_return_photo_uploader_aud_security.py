"""Decisions 2261 and 2276: a colleague's photo may prove a direct return; a borrower's or another space's never does."""

import pytest

from apps.audit.models import AuditLog
from apps.hardware_requests.models import PublicToolLoan
from apps.makerspaces.models import MakerspaceMembership
from tests.return_helpers import make_member, make_return_evidence
from tests.test_admin_direct_loans import allow_uploaded, issue_direct_product_loan, make_admin, make_space, return_body

pytestmark = pytest.mark.django_db


def test_a_colleagues_photo_proves_a_return_and_the_record_names_both(monkeypatch):
    space = make_space("return-uploader")
    admin = make_admin(space)
    client, loan, _product = issue_direct_product_loan(space, admin)
    allow_uploaded(monkeypatch)
    colleague = make_member("return-uploader-colleague", space)
    photo = make_return_evidence(space, colleague)
    done = client.post(f"/api/v1/admin/direct-loans/{loan.pk}/return", return_body(photo, loan=loan), format="json")
    assert done.status_code == 200, done.data
    row = AuditLog.objects.get(action="evidence.attached", target_type="evidence.evidencephoto", target_id=str(photo.pk))
    assert row.actor_id == admin.pk and row.meta["uploaded_by_id"] == colleague.pk


@pytest.mark.parametrize("whose", ["borrower", "former_colleague", "other_space"])
def test_any_other_photo_answers_like_an_unknown_one(monkeypatch, whose):
    space = make_space("return-uploader")
    admin = make_admin(space)
    client, loan, _product = issue_direct_product_loan(space, admin)
    allow_uploaded(monkeypatch)
    url = f"/api/v1/admin/direct-loans/{loan.pk}/return"
    if whose == "borrower":
        photo = make_return_evidence(space, loan.requester)
    elif whose == "former_colleague":
        left = make_member("return-uploader-left", space)
        photo = make_return_evidence(space, left)
        MakerspaceMembership.all_tracks.filter(user=left).update(status="revoked")
    else:
        other = make_space("return-uploader-other")
        photo = make_return_evidence(other, make_member("return-uploader-there", other))
    before = photo.consumption_state
    refused = client.post(url, return_body(photo, loan=loan), format="json")
    unknown = client.post(url, {**return_body(photo, loan=loan), "evidence_id": 99999999}, format="json")
    assert refused.status_code == 400
    assert (unknown.status_code, unknown.data) == (refused.status_code, refused.data)
    loan.refresh_from_db()
    assert loan.status == PublicToolLoan.Status.CHECKED_OUT
    photo.refresh_from_db()
    assert photo.consumption_state == before != "consumed"
    mine = client.post(url, return_body(make_return_evidence(space, admin), loan=loan), format="json")
    assert mine.status_code == 200, mine.data

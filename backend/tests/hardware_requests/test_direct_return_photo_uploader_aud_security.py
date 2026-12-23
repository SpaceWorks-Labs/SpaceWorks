"""persona-fx-lending-r4 L2: a direct return is recorded with the recorder's own photo."""

import pytest

from apps.hardware_requests.models import PublicToolLoan
from tests.return_helpers import make_member, make_return_evidence
from tests.test_admin_direct_loans import allow_uploaded, issue_direct_product_loan, make_admin, make_space, return_body

pytestmark = pytest.mark.django_db


def test_a_colleagues_photo_does_not_prove_my_return(monkeypatch):
    space = make_space("return-uploader")
    admin = make_admin(space)
    client, loan, _product = issue_direct_product_loan(space, admin)
    allow_uploaded(monkeypatch)
    url = f"/api/v1/admin/direct-loans/{loan.pk}/return"
    borrowed = make_return_evidence(space, make_member("return-uploader-colleague", space))
    refused = client.post(url, return_body(borrowed, loan=loan), format="json")
    assert refused.status_code == 400
    # Exactly the answer an unknown photo gets.
    unknown = client.post(url, {**return_body(borrowed, loan=loan), "evidence_id": 99999999}, format="json")
    assert (unknown.status_code, unknown.data) == (refused.status_code, refused.data)
    loan.refresh_from_db()
    assert loan.status == PublicToolLoan.Status.CHECKED_OUT
    mine = client.post(url, return_body(make_return_evidence(space, admin), loan=loan), format="json")
    assert mine.status_code == 200, mine.data

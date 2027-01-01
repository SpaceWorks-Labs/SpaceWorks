"""A guest's signed donation links of a closed space (decision 2327, servability-r2 F3). No database."""
from types import SimpleNamespace

import pytest
from django.utils import timezone
from rest_framework.exceptions import NotFound
from rest_framework.test import APIRequestFactory

from apps.makerspaces.models import Makerspace
from apps.payments.donations import views_guest as views

CLOSED = [("active", True), ("suspended", False), ("aborted", False), ("importing", False)]


@pytest.fixture
def link(monkeypatch):
    """What the signed link names, with every switch of the space on."""
    monkeypatch.setattr(views, "feature_enabled", lambda *_args: True)

    def put(state="active", archived=False, paid=False):
        space = Makerspace(pk=1, lifecycle_state=state, archived_at=timezone.now() if archived else None)
        row = SimpleNamespace(makerspace=space, makerspace_id=1, paid_at=timezone.now() if paid else None,
                              tax_receipt={"number": "80G-1"})
        monkeypatch.setattr(views, "resolve_link", lambda *_args, **_kw: row)
        return row
    return put


@pytest.mark.parametrize("state, archived", CLOSED)
def test_a_closed_space_refuses_the_unpaid_gift_and_the_pledge(link, state, archived):
    link(state, archived)
    for resolve in (views._gift, views._pledge):
        with pytest.raises(NotFound) as refused:
            resolve("token")
        assert refused.value.detail["code"] == "donation_link_invalid"


@pytest.mark.parametrize("state, archived", CLOSED)
def test_a_paid_gift_and_its_receipt_stay_readable(link, monkeypatch, state, archived):
    gift = link(state, archived, paid=True)
    assert views._gift("token") is gift
    monkeypatch.setattr(views, "require_feature", lambda *_args: None)
    monkeypatch.setattr("apps.payments.donations.tax_receipt_pdf.pdf_response", lambda row, **_more: views.Response(row.tax_receipt))
    answer = views.GuestTaxReceiptView.as_view(throttle_classes=[])(APIRequestFactory().get("/"), token="token")
    assert answer.status_code == 200 and answer.data == {"number": "80G-1"}


def test_an_open_space_takes_both(link):
    row = link()
    assert views._gift("token") is row and views._pledge("token") is row

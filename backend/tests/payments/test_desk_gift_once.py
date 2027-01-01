"""money-once: a gift taken at the desk is booked once per Idempotency-Key. The first test needs no database."""

from contextlib import contextmanager, nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory
from rest_framework.parsers import JSONParser

from apps.hardware_requests.submission_idempotency import IdempotencyKeyReused
from apps.payments.donations import services, views_staff
from tests.once_helpers import BOOKED

BODY = {"amount": "10", "donor_name": "Ravi", "settlement": {"method": "cash", "reference": "",
                                                             "received_at": "2026-01-05T09:30:00Z"}}


def test_a_repeated_gift_is_booked_once(monkeypatch):
    space, booked = SimpleNamespace(pk=2), []

    @contextmanager
    def write(*_args, **_kwargs):
        yield space

    def prior(_space, key):
        for row in booked:
            if row.key and row.key.key == key.key:
                if row.key.payload != key.payload:
                    raise IdempotencyKeyReused()
                return row, None
        return None

    def record(_space, donor, *, key=None, **_details):
        booked.append(SimpleNamespace(pk=len(booked) + 1, key=key, created_at=BOOKED))
        return booked[-1]
    monkeypatch.setattr(views_staff, "staff_space", lambda *args, **kwargs: space)
    monkeypatch.setattr(views_staff, "tenant_write", write)
    monkeypatch.setattr(views_staff, "tax_key", lambda *args: nullcontext())
    monkeypatch.setattr(views_staff, "payments_by_gift", lambda *args: {})
    monkeypatch.setattr(views_staff, "awaiting_by_gift", lambda *args: {})
    monkeypatch.setattr(views_staff.s, "DonationSerializer", lambda row=None, context=None, **_more: SimpleNamespace(data={"id": row.pk}))
    monkeypatch.setattr("apps.payments.donations.tax_receipts.clean_request", lambda *args: (False, "", ""))
    monkeypatch.setattr("apps.makerspaces.anonymous_requesters.get_or_create_anonymous_requester", lambda _space: None)
    monkeypatch.setattr(services, "clean_amount", lambda _space, amount: amount)
    monkeypatch.setattr(services, "open_campaign", lambda *args, **kwargs: None)
    monkeypatch.setattr(services, "prior_gift", prior)
    monkeypatch.setattr(services, "record_desk_gift", record)

    def send(key="", actor=3, **changed) -> Response:
        headers = {"HTTP_IDEMPOTENCY_KEY": key} if key else {}
        request = Request(APIRequestFactory().post("/", {**BODY, **changed}, format="json", **headers), parsers=[JSONParser()])
        request.user = SimpleNamespace(pk=actor)
        return views_staff.DonationListView().post(request, 2)

    first, again = send("k1"), send("k1")
    assert first.data == again.data == {"id": 1} and len(booked) == 1
    assert "Idempotency-Replayed" not in first.headers
    assert again.headers["Idempotency-Replayed"] == BOOKED.isoformat()
    # The giver is part of what the key stands for.
    with pytest.raises(IdempotencyKeyReused):
        send("k1", donor_name="Asha")
    # The key belongs to the person: somebody else's equal key is their own gift.
    send("k1", actor=4), send("k2"), send()
    assert len(booked) == 4


@pytest.mark.django_db
def test_the_route_books_once():
    from apps.payments.donations.models import Donation
    from tests.l18_local.helpers import client, setup

    space, manager, _donor = setup("gift-once", "charges.enabled", "charges.donations")
    api = client(manager)
    body = {**BODY, "settlement": {**BODY["settlement"], "received_at": (timezone.now() - timedelta(hours=1)).isoformat()}}
    url = f"/api/v1/admin/makerspace/{space.pk}/donations"
    first, again = (api.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="k1") for _ in range(2))
    assert (first.status_code, again.status_code, again.data["id"]) == (201, 201, first.data["id"]), first.data
    assert again.headers["Idempotency-Replayed"]
    assert Donation.objects.filter(makerspace=space).count() == 1

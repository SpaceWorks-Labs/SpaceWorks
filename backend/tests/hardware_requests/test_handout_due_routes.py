"""PostgreSQL: the desk sees the due time before it confirms, and may set its own (persona-fx-borrowers F2, F4)."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.hardware_requests.models import PublicToolLoan
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world

pytestmark = pytest.mark.django_db


def _issue(client, space, actor, product, evidence, **extra):
    return client.post(reverse("hardware_requests:direct-loans", args=[space.pk]), {
        "borrower_id": actor.pk, "evidence_id": evidence.pk, "items": [{"product_id": product.pk, "quantity": 1}], **extra},
        format="json")


def test_the_preview_names_the_due_time_the_handout_gets(monkeypatch):
    space, client, actor, product, issue, _returned = handout_world(False, monkeypatch)
    url = reverse("hardware_requests:direct-loan-due", args=[space.pk])
    seen = client.get(url, {"borrower_id": actor.pk, "product_id": [product.pk]})
    assert seen.status_code == 200, seen.data
    assert seen.data["on_site_only"] is False
    made = _issue(client, space, actor, product, issue)
    assert made.status_code == 201, made.data
    assert abs(parse_datetime(made.data["due_at"]) - parse_datetime(seen.data["due_at"])) < timedelta(minutes=5)
    assert client.get(url, {"borrower_id": 999999}).status_code == 403
    assert client.get(url).status_code == 400


def test_a_typed_due_time_is_stored_and_one_beyond_the_maximum_is_400(monkeypatch):
    space, client, actor, product, issue, _returned = handout_world(False, monkeypatch)
    late = _issue(client, space, actor, product, issue, due_at=(timezone.now() + timedelta(days=400)).isoformat())
    assert (late.status_code, late.data["code"]) == (400, "due_too_late")
    due = timezone.now() + timedelta(days=2)
    made = _issue(client, space, actor, product, issue, due_at=due.isoformat())
    assert made.status_code == 201, made.data
    loan = PublicToolLoan.objects.get(pk=made.data["id"])
    assert loan.due_at == due and loan.request.return_due_at == due

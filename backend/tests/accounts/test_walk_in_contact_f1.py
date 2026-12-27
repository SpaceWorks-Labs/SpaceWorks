"""PostgreSQL: loan mail for a walk-in who confirmed the address, and returning walk-ins (persona-fx-borrowers F1, F5)."""
import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts import walk_in_contact as contact
from apps.audit.models import AuditLog
from apps.hardware_requests.models import PublicToolLoan
from apps.hardware_requests.notifications_p2_email import allowed, proven_address
from apps.integrations.models_contract import NotificationEnvelope
from apps.makerspaces.models import Makerspace
from tests.accounts.account_factories import make_staff
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.p3_fixbe_helpers import staff_presence

pytestmark = pytest.mark.django_db


@pytest.fixture
def mails(monkeypatch):
    sent = []
    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", lambda **kw: sent.append(kw))
    return sent


def _add(client, space, **body):
    return client.post(reverse("admin-walk-in-member-create", kwargs={"makerspace_id": space.pk}), body, format="json")


def _confirm(mail):
    token = mail["text_body"].split("#token=", 1)[1].split()[0]
    return APIClient().post(reverse("auth-walk-in-contact-confirm"), {"token": token}, format="json")


def test_a_walk_in_confirms_once_and_loan_mail_then_reaches_that_address_only(
        mails, monkeypatch, django_capture_on_commit_callbacks):
    space, client, _actor, product, evidence, _returned = handout_world(False, monkeypatch)
    with django_capture_on_commit_callbacks(execute=True):
        added = _add(client, space, display_name="Walk In", email="walkin-2133@example.test")
    assert added.status_code == 201, added.data
    staff_presence(get_user_model().objects.get(pk=added.data["user_id"]), space)  # a handout needs them there
    with django_capture_on_commit_callbacks(execute=True):
        made = client.post(reverse("hardware_requests:direct-loans", args=[space.pk]), {
            "borrower_id": added.data["user_id"], "evidence_id": evidence.pk,
            "items": [{"product_id": product.pk, "quantity": 1}]}, format="json")
    assert made.status_code == 201, made.data
    links = [mail for mail in mails if mail.get("event") == "walk_in_contact_link"]
    assert [mail["to_email"] for mail in links] == ["walkin-2133@example.test"]  # one mail, not one per handout
    loan = PublicToolLoan.objects.get(pk=made.data["id"])
    envelope = NotificationEnvelope.objects.filter(audience="requester", source_kind="hardware.request",
                                                   source_id=loan.request_id).first()
    assert envelope is not None and not proven_address(envelope)
    assert _confirm(links[0]).status_code == 200
    envelope.recipient.refresh_from_db()
    assert proven_address(envelope) and allowed(envelope)
    assert envelope.recipient.is_walk_in and envelope.recipient.email_verified_at is None
    again = _confirm(links[0])
    assert again.status_code == 400 and again.data["code"] == "contact_link_invalid"
    assert AuditLog.objects.filter(action=contact.CONFIRMED, makerspace=space).count() == 1
    envelope.recipient.email = "moved-2133@example.test"
    assert not proven_address(envelope)


def test_a_returning_walk_in_is_found_by_phone_and_not_recorded_twice(mails, monkeypatch):
    space, client, _actor, *_ = handout_world(False, monkeypatch)
    first = _add(client, space, display_name="Returning Ada", phone="0151 234567")
    assert first.status_code == 201, first.data
    people = reverse("hardware_requests:direct-loan-members", args=[space.pk])
    assert [row["user_id"] for row in client.get(people, {"q": "234567"}).data["results"]] == [first.data["user_id"]]
    again = _add(client, space, display_name="Ada", phone="0151-234 567")
    assert again.status_code == 409 and again.data["code"] == "possible_duplicate"
    assert again.data["candidates"] == [{"user_id": first.data["user_id"], "display_name": "Returning Ada"}]
    same = _add(client, space, display_name="Ada", phone="0151 234567", existing_user_id=first.data["user_id"])
    assert same.status_code == 201 and same.data["user_id"] == first.data["user_id"]
    other = _add(client, space, display_name="Ada's sister", phone="0151 234567", another_person=True)
    assert other.status_code == 201 and other.data["user_id"] != first.data["user_id"]


def test_a_walk_in_of_another_space_never_appears(mails, monkeypatch):
    space, client, *_ = handout_world(False, monkeypatch)
    elsewhere = Makerspace.objects.create(name="Elsewhere", slug="elsewhere-2135")
    from apps.makerspaces.walk_in_services import create_walk_in_member
    create_walk_in_member(make_staff(elsewhere, username="elsewhere-2135-staff"), elsewhere, display_name="Foreign", phone="0151 234567")
    people = reverse("hardware_requests:direct-loan-members", args=[space.pk])
    assert client.get(people, {"q": "234567"}).data["results"] == []
    assert _add(client, space, display_name="Ada", phone="0151 234567").status_code == 201

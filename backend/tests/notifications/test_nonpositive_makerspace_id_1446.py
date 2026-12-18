"""Decision 1446: URL makerspace ID zero has the missing-space response."""

from uuid import uuid4

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.notifications.models_inbox import NotificationInboxRow
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.notifications.test_inbox_conditions_246 import _space
from tests.payments.account_helpers import make_payer
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]
MISSING_ID = 999999999


@pytest.fixture
def active_member():
    space = _space("nonpositive-space-1446")
    return space, make_payer("nonpositive-member-1446", space)


def url(route, makerspace_id):
    return reverse(route, kwargs={"makerspace_id": makerspace_id})


def assert_same_error(zero, comparison, status, code):
    assert zero.status_code == comparison.status_code == status
    assert zero.json()["code"] == comparison.json()["code"] == code
    assert zero.content == comparison.content


@pytest.mark.parametrize(("method", "route"), [
    ("get", "notifications:inbox-list"),
    ("get", "notifications:member-preferences"),
    ("patch", "notifications:member-preferences"),
    ("get", "notifications:announcement-feed"),
    ("get", "notifications:browser-alert-subscriptions"),
    ("get", "notifications:browser-firebase-config"),
    ("post", "notifications:browser-firebase-may-resume"),
    ("post", "notifications:browser-firebase-challenge"),
    ("post", "notifications:browser-firebase-confirm"),
    ("get", "contract-endpoints"),
    ("post", "notification-slack-install"),
])
def test_active_member_sees_the_same_404_for_zero_and_a_missing_id(active_member, method, route):
    _, member = active_member
    request = getattr(authenticated_client(member), method)
    assert_same_error(request(url(route, 0)), request(url(route, MISSING_ID)), 404, "not_found")


def test_inbox_read_all_at_zero_writes_nothing(active_member):
    space, member = active_member
    NotificationInboxRow.objects.create(
        makerspace=space, user=member, feature="hardware_requests", event="issued",
        event_key=uuid4(), audience="member", title="Unread notification",
    )
    client = authenticated_client(member)
    route = "notifications:inbox-read-all"
    before = list(NotificationInboxRow.objects.order_by("pk").values())
    with no_domain_writes():
        zero = client.post(url(route, 0))
    missing = client.post(url(route, MISSING_ID))
    assert_same_error(zero, missing, 404, "not_found")
    assert list(NotificationInboxRow.objects.order_by("pk").values()) == before


@pytest.mark.parametrize(("field", "value"), [
    ("is_active", False),
    ("access_status", User.AccessStatus.RESTRICTED),
])
def test_inbox_checks_account_status_before_a_zero_id(active_member, field, value):
    space, member = active_member
    client = authenticated_client(member)
    setattr(member, field, value)
    member.save(update_fields=[field])
    route = "notifications:inbox-list"
    zero = client.get(url(route, 0))
    assert_same_error(zero, client.get(url(route, space.pk)), 403, "permission_denied")
    assert_same_error(zero, client.get(url(route, MISSING_ID)), 403, "permission_denied")


@pytest.mark.parametrize(("route", "code"), [
    ("email-bounce-webhook", "permission_denied"),
    ("notification-slack-inbound", "invalid_signature"),
])
def test_signed_webhook_at_zero_keeps_the_missing_space_signature_refusal(route, code):
    client = APIClient()
    zero = client.post(url(route, 0), {}, format="json")
    missing = client.post(url(route, MISSING_ID), {}, format="json")
    assert_same_error(zero, missing, 403, code)


def test_slack_oauth_at_zero_keeps_the_missing_space_proof_refusal():
    client = APIClient()
    route = "notification-slack-oauth"
    query = {"state": "state-never-issued", "code": "provider-code"}
    zero = client.get(url(route, 0), query)
    missing = client.get(url(route, MISSING_ID), query)
    assert zero.status_code == missing.status_code == 400
    assert zero.data["proof"].code == missing.data["proof"].code == "invalid"
    assert zero.content == missing.content

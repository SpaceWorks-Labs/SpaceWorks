"""Regression coverage for the member and public-screen fixes in fx-o."""

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from unittest.mock import Mock
from types import SimpleNamespace

import pytest
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import PasswordResetEnvelope, PasswordResetEnvelopeStatus, User
from apps.audit.models import AuditLog
from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem, PublicToolLoan
from apps.apiclients.models_tokens import PersonalAccessToken
from apps.evidence.storage import EvidenceValidationResult
from apps.inventory.public_stats_activity import lending_loans
from apps.inventory.public_stats_period import period_window
from apps.maintenance.models import IssueReport
from apps.makerspaces import member_card_services
from apps.notifications.models_inbox import MemberNotificationPreference
from apps.notifications.models_preferences import NotificationPreference
from apps.makerspaces.member_loans import member_loans
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_membership_freeze import MembershipFreeze
from apps.operations.requests_hub.sources_lending import LOAN_REQUEST
from apps.payments import document_snapshot
from apps.payments.models import DonationPledge, MakerspacePaymentSettings
from apps.payments.tax.models_tax import MakerspaceTaxSettings
from apps.shop.models import ShopOrder
from tests.accounts.account_factories import make_staff
from tests.accounts.password_reset_helpers import issue_otp
from tests.events.checkin_helpers import make_member
from tests.hardware_requests.loan_policy_helpers import setup_loan
from tests.inventory.test_mod1b_watch_routes import client_for as watch_client, url as watch_url, world as watch_world
from tests.maintenance.l16_helpers import loan as make_issue_loan, world as issue_world
from tests.l3_local.helpers import card_space, client as card_client, manager as card_manager, member as card_member
from tests.l18_local.helpers import CODE, client as donor_client, fixed_code, setup as donation_space
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client, make_product, make_space
from tests.shop import helpers as shop
from tests.test_public_self_checkout import checkout_payload, checkout_url, eligible_member, make_qr, member_client, return_payload, return_url

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("verified", [False, True])
def test_password_policy_is_only_exposed_after_verification(monkeypatch, verified):
    user = User.objects.create_user(username="fx-o-reset", email="reset@example.test",
                                    password="Previous-strong-497!", access_status=User.AccessStatus.ACTIVE)
    code = issue_otp(user, monkeypatch)
    if not verified:
        code = "111111" if code != "111111" else "222222"

    response = APIClient().post(reverse("auth-reset-password"),
                                {"email": user.email, "code": code, "new_password": ""}, format="json")

    assert response.status_code == 400
    if verified:
        assert response.json() == {"new_password": ["This password may not be blank."], "code": "password_policy"}
    else:
        assert response.json() == {"detail": "Invalid or expired verification code.", "code": "invalid"}
    envelope = PasswordResetEnvelope.objects.get(user=user)
    assert envelope.status == PasswordResetEnvelopeStatus.ISSUED
    assert envelope.attempts == (0 if verified else 1)
    assert envelope.consumed_at is None


def make_request_with_items(*, pending=False):
    space = make_space("fx-o-loan")
    user = make_member(space, username="fx-o-borrower")
    now = timezone.now()
    request = HardwareRequest.objects.create(
        makerspace=space, requester=user, requester_username=user.username,
        issued_at=None if pending else now, status="pending_approval" if pending else "partially_returned",
    )
    drill = make_product(space, name="Drill")
    bits = make_product(space, name="Bits")
    multimeter = make_product(space, name="Multimeter")
    HardwareRequestItem.objects.create(request=request, product=drill, requested_quantity=25,
                                       accepted_quantity=3, issued_quantity=3, returned_quantity=1)
    HardwareRequestItem.objects.create(request=request, product=bits, requested_quantity=1,
                                       accepted_quantity=1, issued_quantity=1, returned_quantity=1)
    HardwareRequestItem.objects.create(request=request, product=multimeter, requested_quantity=1)
    return space, user, request, now


def test_member_loan_label_lists_quantities_only_for_items_still_out():
    space, user, request, now = make_request_with_items()
    rows = member_loans(space, user, now)
    assert [(row["request_id"], row["label"]) for row in rows] == [(request.pk, "2 × Drill")]


def test_requests_hub_preapproval_subtitle_shows_each_requested_quantity():
    _space, _user, request, now = make_request_with_items(pending=True)
    row = LOAN_REQUEST.project(request, now)
    assert row["subtitle"] == "25 × Drill, 1 × Bits, 1 × Multimeter"


@pytest.mark.parametrize("inclusive, unit_price", [(True, "1180.00"), (False, "1000.00")])
def test_shop_order_returns_frozen_gross_total_and_tax_treatment(inclusive, unit_price):
    space = shop.shop_space("fx-o-shop", "billing.tax", "shop.online", "shop.holds")
    MakerspacePaymentSettings.objects.update_or_create(makerspace=space, defaults={"default_currency": "inr"})
    MakerspaceTaxSettings.objects.create(makerspace=space, mode="gst_india", gstin="29ABCDE1234F1ZW",
                                         state_code="29", rate_bps=1800, prices_include_tax=inclusive)
    _product, variant = shop.product(space, shop.manager(space), price=unit_price)
    response = shop.client(shop.member(space)).post(
        reverse("public-shop-orders", kwargs={"makerspace_slug": space.slug}),
        {"lines": [shop.line(variant)]}, format="json",
    )
    assert response.status_code == 201, response.json()
    body = response.json()["order"]
    assert body["tax_inclusive"] is inclusive
    assert Decimal(body["total"]) == Decimal(unit_price)
    assert Decimal(body["tax_total"]) == Decimal("180.00")
    assert Decimal(body["amount_due"]) == shop.payment_for(ShopOrder.objects.get(pk=body["id"])).amount == Decimal("1180.00")


@pytest.mark.parametrize("guest", [False, True])
def test_pledge_replay_returns_original_even_with_consumed_guest_code(monkeypatch, guest):
    space, _manager, donor = donation_space("fx-o-pledge", "finance.recurring_donations",
                                           "charges.enabled", "charges.donations")
    prefix = f"/api/v1/public/{space.slug}/donations"
    payload = {"amount": "100", "interval": "monthly"}
    client = APIClient() if guest else donor_client(donor)
    if guest:
        fixed_code(monkeypatch)
        email = "fx-o-guest@example.test"
        sent = client.post(f"{prefix}/email-code", {"donor_email": email}, format="json")
        assert sent.status_code == 202
        payload.update(donor_name="Guest", donor_email=email, email_code=CODE)
    key = str(uuid4())

    first = client.post(f"{prefix}/pledges", payload, format="json", HTTP_IDEMPOTENCY_KEY=key)
    second = client.post(f"{prefix}/pledges", payload, format="json", HTTP_IDEMPOTENCY_KEY=key)
    changed = client.post(f"{prefix}/pledges", {**payload, "amount": "200"}, format="json", HTTP_IDEMPOTENCY_KEY=key)

    assert first.status_code == 201, first.json()
    assert second.status_code == 200, second.json()
    assert second.json()["id"] == first.json()["id"]
    assert bool(second.json()["manage_token"]) is guest
    assert changed.status_code == 400 and changed.json()["code"] == "idempotency_key_reused"
    assert DonationPledge.objects.filter(makerspace=space).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="pledge.created").count() == 1


def test_desk_print_faces_are_reads_and_the_record_call_is_idempotent():
    space = card_space("fx-o-print", features=("membership.card_desk_print",))
    manager = card_manager(space)
    _member, membership = card_member(space, "print-owner")
    card = member_card_services.issue_card(manager, membership)
    client = card_client(manager)
    url = reverse("admin-member-card-print-face", args=[card.pk])
    assert client.get(url, {"side": "front"}).status_code == 200
    back_failed = client.get(url, {"side": "back", "stock": "unknown"})
    assert back_failed.status_code == 400 and back_failed.json()["code"] == "invalid"
    assert client.get(url, {"side": "back"}).status_code == 200
    assert client.get(url, {"side": "front"}).status_code == 200
    card.refresh_from_db()
    assert card.print_count == 0
    assert not AuditLog.objects.filter(makerspace=space, action="member_card.printed").exists()
    body = {"operation_id": str(uuid4()), "card_ids": [card.pk]}
    assert client.post(url, body, format="json").status_code == 204
    assert client.post(url, body, format="json").status_code == 204
    card.refresh_from_db()
    assert card.print_count == 1
    assert AuditLog.objects.filter(makerspace=space, action="member_card.printed").count() == 1


def test_staff_membership_pause_filter_finds_a_pause_beyond_the_first_page():
    space = live_space("fx-o-pause", MODULE_KEYS)
    admin = make_staff(space, username="fx-o-pause-admin")
    now = timezone.now()
    members = [make_member(space, username=f"fx-o-pause-{index}") for index in range(26)]
    memberships = [
        MakerspaceMembership.objects.get(makerspace=space, user=member) for member in members
    ]
    for index, membership in enumerate(memberships):
        MembershipFreeze.objects.create(makerspace=space, membership=membership,
                                        starts_at=now + timedelta(seconds=index), resume_at=now + timedelta(days=1))
    response = authenticated_client(admin).get(reverse("admin-membership-pauses", args=[space.pk]),
                                               {"status": "active", "membership": memberships[0].pk})
    assert response.status_code == 200, response.json()
    assert response.json()["count"] == 1
    assert response.json()["results"][0]["membership"] == memberships[0].pk


def test_renewal_retry_returns_one_extension_and_one_audit_entry():
    space, actor, _, _, request, _, client = setup_loan("fx-o-renew")
    url = f"/api/v1/member/makerspaces/{space.pk}/loans/{request.pk}/renew"
    key = str(uuid4())
    for _ in range(2):
        response = client.post(url, {}, format="json", HTTP_IDEMPOTENCY_KEY=key)
        assert response.status_code == 200 and response.json()["renewal_count"] == 1
    request.refresh_from_db()
    assert request.renewal_count == 1
    assert AuditLog.objects.filter(makerspace=space, actor=actor, action="request.renewed").count() == 1


@override_settings(API_CLIENT_AUTH_REQUIRED=False)
def test_exact_checkout_and_return_retries_report_the_existing_handover(monkeypatch):
    space = make_space("fx-o-checkout")
    borrower = eligible_member(space, "fx-o-checkout-borrower")
    product = make_product(space, public_self_checkout_enabled=True)
    qr = make_qr(space, product)
    evidence = Mock(return_value=EvidenceValidationResult(size=1234, content_type="image/png"))
    monkeypatch.setattr("apps.evidence.storage.finalize_upload", evidence)
    client = member_client(borrower)
    body = checkout_payload(space, borrower, qr.payload)
    initial = client.post(checkout_url(space), body, format="json")
    replay = client.post(checkout_url(space), body, format="json")
    assert initial.status_code == 201, initial.json()
    assert replay.status_code == 200 and replay.json()["public_token"] == initial.json()["public_token"]
    assert PublicToolLoan.objects.filter(makerspace=space, requester=borrower).count() == 1
    borrower.access_status = User.AccessStatus.RESTRICTED
    borrower.save(update_fields=["access_status"])
    body = return_payload(space, borrower, qr.payload)
    for _ in range(2):
        returned = client.post(return_url(space), body, format="json")
        assert returned.status_code == 200 and returned.json()["public_token"] == initial.json()["public_token"]
    assert AuditLog.objects.filter(makerspace=space, action="public_tool.returned").count() == 1


def test_problem_report_key_replays_without_a_second_issue_or_audit():
    world = issue_world("fx-o-report")
    request, borrower = make_issue_loan(world)
    client = authenticated_client(borrower)
    url = "/api/v1/member/issues"
    body = {"loan_id": request.pk, "makerspace_id": world.space.pk, "title": "Loose tip", "description": "The tip moves."}
    key = str(uuid4())
    made = client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY=key)
    replay = client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY=key)
    changed = client.post(url, {**body, "title": "Other problem"}, format="json", HTTP_IDEMPOTENCY_KEY=key)
    assert made.status_code == 201, made.json()
    assert replay.status_code == 200 and replay.json() == made.json()
    assert changed.status_code == 409 and changed.json()["code"] == "idempotency_key_reused"
    assert IssueReport.objects.filter(makerspace=world.space, reporter=borrower).count() == 1
    assert AuditLog.objects.filter(makerspace=world.space, action="issue.reported").count() == 1


def test_access_token_key_never_mints_or_reveals_a_second_token():
    space = make_space("fx-o-token")
    user = make_member(space, username="fx-o-token-member")
    client = authenticated_client(user)
    url = reverse("auth-access-tokens")
    key = str(uuid4())
    body = {"name": "Calendar", "scopes": ["account:read"], "expires_in_days": 7}
    made = client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY=key)
    replay = client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY=key)
    assert made.status_code == 201 and made.json()["token"].startswith("swpat_")
    assert replay.status_code == 409 and replay.json()["code"] == "token_already_created"
    assert replay.json()["token_id"] == made.json()["id"]
    assert "token" not in replay.json()
    assert PersonalAccessToken.objects.filter(user=user).count() == 1


def test_public_loan_counts_accept_mixed_lines_without_counting_hidden_only_loans():
    space = make_space("fx-o-stats")
    borrower = make_member(space, username="fx-o-stats-reader")
    visible = make_product(space, name="Drill", public_availability_mode="exact_count")
    hidden = make_product(space, name="Hidden quantity", public_availability_mode="hidden")
    now = timezone.now()
    for index in range(4):
        request = HardwareRequest.objects.create(makerspace=space, requester=borrower,
                                                 status="issued", issued_at=now - timedelta(days=1))
        HardwareRequestItem.objects.create(request=request, product=hidden, requested_quantity=1, issued_quantity=1)
        if index < 3:
            HardwareRequestItem.objects.create(request=request, product=visible, requested_quantity=1, issued_quantity=1)
    assert lending_loans(space, period_window(space, "all", now)) == {"value": 3, "suppressed": False}


def test_channel_preferences_return_the_effective_opt_out():
    space = live_space("fx-o-preferences", MODULE_KEYS)
    member = make_member(space, username="fx-o-preferences-member")
    NotificationPreference.objects.create(makerspace=space, user=member, category="events",
                                          channels=["email", "in_app"], email_fallback=True)
    MemberNotificationPreference.objects.create(makerspace=space, user=member, feature="events",
                                                channel="email", enabled=False)
    url = f"/api/v1/integrations/makerspace/{space.pk}/personal/preferences"
    response = authenticated_client(member).get(url)
    assert response.status_code == 200, response.json()
    events = next(row for row in response.json()["preferences"] if row["category"] == "events")
    assert events["channels"] == ["in_app"] and events["email_fallback"] is False


@override_settings(API_CLIENT_AUTH_REQUIRED=False)
def test_checkout_replies_with_asset_qr_reason_for_a_product_label(monkeypatch):
    monkeypatch.setattr("apps.evidence.storage.finalize_upload",
                        Mock(return_value=EvidenceValidationResult(size=1234, content_type="image/png")))
    space = make_space("fx-o-asset-label")
    member = eligible_member(space, "fx-o-label-borrower")
    product = make_product(space, public_self_checkout_enabled=True, tracking_mode="individual")
    qr = make_qr(space, product)
    response = member_client(member).post(checkout_url(space), checkout_payload(space, member, qr.payload), format="json")
    assert response.status_code == 400 and response.json()["code"] == "asset_qr_required"
    assert not PublicToolLoan.objects.filter(makerspace=space, requester=member).exists()


def test_stock_watch_read_reports_only_the_callers_active_subscription():
    space, member, product = watch_world("fx-o-watch")
    other = make_member(space, username="fx-o-watch-other")
    url = watch_url(space, product)
    client = watch_client(member)
    first = client.get(url)
    assert first.status_code == 200 and first.json() == {"subscribed": False}
    subscribed = client.post(url, {}, format="json")
    assert subscribed.status_code == 200 and subscribed.json() == {"subscribed": True}
    again = client.get(url)
    assert again.status_code == 200 and again.json() == {"subscribed": True}
    others = watch_client(other).get(url)
    assert others.status_code == 200 and others.json() == {"subscribed": False}
    assert AuditLog.objects.filter(makerspace=space, action="inventory.watch_subscribed").count() == 1


def test_buyer_document_state_is_translated_at_response_time(monkeypatch):
    monkeypatch.setattr(document_snapshot, "gettext", lambda message: f"Translated {message}", raising=False)
    bill = SimpleNamespace(kind="bill", live_payment_status="pending")
    assert document_snapshot.bill_status(bill) == "Translated Unpaid"

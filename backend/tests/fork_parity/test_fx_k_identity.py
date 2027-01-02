"""Identity and membership regressions from the production fork audit."""
import logging
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from types import SimpleNamespace

import pytest
from django.core.checks import Error, Tags, run_checks
from django.core.management import CommandError, call_command
from django.db import IntegrityError
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.accounts import rbac
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.inventory.models import PublicAvailabilityMode
from apps.makerspaces import membership_legacy, membership_services
from apps.makerspaces.models import MakerspaceMembership, MakerspaceMembershipSettings, MembershipRequest
from apps.organizations.models import Organization, OrganizationMakerspace, OrganizationMembership
from apps.payments.models import Payment
from apps.payments.serializers import MemberPaymentSerializer
from apps.presence.models import PresenceSession
from tests.accounts.account_factories import make_staff
from tests.accounts.claim_helpers_p7 import redeemed_claim, start_claim_presence
from tests.accounts.reauth_helpers import force_recent_authenticate
from tests.accounts.ua1_helpers import platform
from tests.makerspaces.test_member_verification_http import member, token_client
from tests.makerspaces.test_membership_j2 import client_for, manager, membership, role, space, user
from tests.module_helpers import disable_module
from tests.payments.test_track3_booking_event_charging import enable_payments
from tests.test_public_stats import make_product, make_request_item, make_space, public_stats_url

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("configured", [False, True])
def test_mb2_staff_revocation_requires_approval_for_open_rejoin(configured):
    makerspace = space("fx-k-open-rejoin", membership_policy="open")
    if configured:
        MakerspaceMembershipSettings.objects.update_or_create(
            makerspace=makerspace, defaults={"configured": True, "join_mode": "open"},
        )
    actor = manager(makerspace)
    person = user("fx-k-rejoin")
    row = membership(person, makerspace)
    membership_services.revoke_membership(actor, row, "Conduct")

    response = client_for(person).post(f"/api/v1/public/{makerspace.slug}/membership-requests", {}, format="json")

    assert response.status_code == 201, response.data
    request = MembershipRequest.objects.get(pk=response.data["request_id"])
    assert response.data == {"outcome": "requested", "request_id": request.pk, "state": "requested"}
    row.refresh_from_db()
    assert (row.status, row.revoked_by_id) == ("revoked", actor.pk)
    assert AuditLog.objects.get(action="membership.requested", target_id=str(request.pk)).meta == {
        "rejoin_after_revocation": True,
    }
    approved = membership_services.approve_request(actor, request, role(makerspace, "member"))
    assert (approved.pk, approved.status) == (row.pk, "active")


def test_id2_self_departure_keeps_the_open_rejoin_path():
    makerspace = space("fx-k-voluntary-rejoin", membership_policy="open")
    person = user("fx-k-voluntary-member")
    row = membership(person, makerspace, status="revoked", revoked_by=person)
    joined = membership_services.request_membership(person, makerspace)
    assert joined == {"outcome": "joined", "membership_id": row.pk, "state": "active"}


@pytest.mark.parametrize("configured", [False, True])
def test_mb3_peer_claim_stays_pending_after_staff_revocation(configured):
    makerspace = space("fx-k-peer-rejoin", membership_policy="open", referrals_enabled=True)
    if configured:
        MakerspaceMembershipSettings.objects.update_or_create(
            makerspace=makerspace, defaults={"configured": True, "join_mode": "open"},
        )
    actor = manager(makerspace)
    referrer = user("fx-k-referrer")
    membership(referrer, makerspace, can_refer=True)
    person = user("fx-k-referred")
    row = membership(person, makerspace)
    membership_services.revoke_membership(actor, row)
    invitation = membership_services.refer_membership(referrer, makerspace, person.email)

    client = client_for(person)
    discovery = client.get("/api/v1/memberships/invitations")
    assert discovery.status_code == 200
    assert [(item["id"], item["auto_activates"]) for item in discovery.data["invitations"]] == [(invitation.pk, False)]
    response = client.post(f"/api/v1/memberships/invitations/{invitation.pk}/claim")

    assert response.status_code == 200, response.data
    assert response.data["outcome"] == "pending_approval"
    invitation.refresh_from_db()
    row.refresh_from_db()
    assert (invitation.state, row.status) == ("requested", "revoked")


def test_mb4_referral_claim_checks_revocation_at_locked_activation(monkeypatch):
    makerspace = space("fx-k-racing-referral", referrals_enabled=True)
    actor = manager(makerspace)
    referrer = user("fx-k-racing-referrer")
    membership(referrer, makerspace, can_refer=True)
    invitation = membership_services.refer_membership(referrer, makerspace, "fx-k-racing-target@example.test")
    person = user("fx-k-racing-target")
    row = membership(person, makerspace)
    activate = membership_legacy._activate_membership

    def revoke_before_membership_lock(*args, **kwargs):
        MakerspaceMembership.objects.filter(pk=row.pk).update(status="revoked", revoked_by=actor)
        return activate(*args, **kwargs)

    monkeypatch.setattr(membership_legacy, "_activate_membership", revoke_before_membership_lock)
    claimed = membership_services.claim_invitation(person, invitation.pk)
    row.refresh_from_db()
    assert isinstance(claimed, MembershipRequest)
    assert (claimed.pk, claimed.state, row.status, row.revoked_by_id) == (invitation.pk, "requested", "revoked", actor.pk)
    assert AuditLog.objects.get(action="membership.invitation_claimed", target_id=str(invitation.pk)).meta[
        "rejoin_after_revocation"
    ] is True


def test_id1_verified_legacy_invitation_requires_consent():
    makerspace = space("fx-k-legacy-consent")
    actor = manager(makerspace)
    person = user("fx-k-invitee")
    member_role = role(makerspace, "member")
    invitation = membership_services.invite_membership(actor, makerspace, person.email, member_role)
    client = APIClient()
    force_recent_authenticate(client, actor)
    url = reverse("admin-membership-request-approve", args=[invitation.pk])

    response = client.post(url, {"role_id": member_role.pk}, format="json")

    assert response.status_code == 400, response.data
    assert response.data["code"] == "invitation_not_accepted"
    assert not MakerspaceMembership.objects.filter(makerspace=makerspace, user=person).exists()
    membership_services.claim_invitation(person, invitation.pk)
    assert client.post(url, {"role_id": member_role.pk}, format="json").status_code == 200


def test_mb6_dues_cancellation_failure_keeps_revocation_and_audits_charge(monkeypatch, caplog):
    makerspace = space("fx-k-dues-cancel", membership_policy="open", membership_dues_amount=Decimal("20.00"))
    actor = manager(makerspace)
    enable_payments(makerspace, "membership")
    person = user("fx-k-dues-member")
    outcome = membership_services.request_membership(person, makerspace)
    row = MakerspaceMembership.objects.get(pk=outcome["membership_id"])
    pending = Payment.objects.get(makerspace=makerspace, subject_type=Payment.SubjectType.MAKERSPACE_MEMBERSHIP,
                                  subject_id=row.pk, status=Payment.Status.PENDING)

    def fail_cancel(**kwargs):
        raise IntegrityError("Temporary cancellation failure")

    monkeypatch.setattr("apps.makerspaces.membership_payments.cancel_pending", fail_cancel)
    with caplog.at_level(logging.ERROR, logger="apps.makerspaces.membership_payments"):
        revoked = membership_services.revoke_membership(actor, row)
    assert revoked.status == "revoked"
    pending.refresh_from_db()
    assert pending.status == Payment.Status.PENDING
    failure = AuditLog.objects.get(action="membership.dues_cancel_failed", target_id=str(row.pk))
    assert failure.meta == {"membership_id": row.pk, "payment_ids": [pending.pk]}
    assert any(record.message == "membership_dues_cancel_failed" and record.payment_ids == [pending.pk]
               for record in caplog.records)


def test_mb8_role_assignment_checks_locked_status_and_skips_audit_on_replay():
    makerspace = space("fx-k-role-replay")
    actor = manager(makerspace)
    person = make_staff(makerspace, username="fx-k-role-target", role_slug="event_manager")
    staff_row = MakerspaceMembership.staff_tracks.get(user=person, makerspace=makerspace)
    new_role = role(makerspace, "inventory_manager")

    membership_services.change_role(actor, staff_row, new_role)
    membership_services.change_role(actor, staff_row, new_role)

    assert AuditLog.objects.filter(action="staff.roles_changed", makerspace=makerspace).count() == 1
    assert AuditLog.objects.get(action="membership.role_changed", makerspace=makerspace).meta == {
        "role_ids": [new_role.pk],
    }
    community = membership(person, makerspace)
    membership_services.revoke_membership(actor, community)
    assert community.status == "active"
    with pytest.raises(ValidationError) as refusal:
        membership_services.change_role(actor, community, role(makerspace, "member"))
    assert str(refusal.value.detail["code"]) == "membership_inactive"
    assert AuditLog.objects.filter(action="membership.role_changed", makerspace=makerspace).count() == 1


@pytest.mark.parametrize("action", [rbac.Action.EDIT_INVENTORY, rbac.Action.MANAGE_QR, rbac.Action.ISSUE_DIRECT_LOAN])
def test_a3_organization_inventory_grant_agrees_in_check_scope_and_browser_api(action):
    makerspace = space("fx-k-org-inventory")
    other = space("fx-k-org-inventory-other")
    org = Organization.objects.create(name="Inventory organization", slug="fx-k-inventory-org")
    OrganizationMakerspace.objects.create(organization=org, makerspace=makerspace, relationship="manager")
    person = user("fx-k-inventory-grantee")
    OrganizationMembership.objects.create(organization=org, user=person, granted_actions=[action])

    assert rbac.can(person, rbac.Action.VIEW_INVENTORY, makerspace.pk)
    assert rbac.makerspaces_for_action(person, rbac.Action.VIEW_INVENTORY) == {makerspace.pk}
    assert not rbac.can(person, rbac.Action.VIEW_INVENTORY, other.pk)
    client = client_for(person)
    inventory = client.get(f"/api/v1/admin/makerspace/{makerspace.pk}/inventory")
    assert inventory.status_code == 200, inventory.data
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200, me.data
    listing = next(row for row in me.data["makerspaces"] if row["id"] == makerspace.pk)
    assert listing["actions"] == sorted([action, rbac.Action.VIEW_INVENTORY])


@pytest.mark.parametrize("state", [{"access_status": "suspended"}, {"is_active": False}])
def test_a5_direct_rbac_refuses_ineligible_staff(state):
    makerspace = space("fx-k-ineligible-staff")
    actor = manager(makerspace)
    assert rbac.can(actor, rbac.Action.MANAGE_MAKERSPACE, makerspace.pk)
    User.objects.filter(pk=actor.pk).update(**state)
    actor.refresh_from_db()
    assert rbac.can(actor, rbac.Action.MANAGE_MAKERSPACE, makerspace.pk) is False


@pytest.mark.parametrize("key", [
    "   ", "dev-insecure-change-me", "replace-with-a-long-random-secret", "django-insecure-" + "x1y2z3" * 10,
    "please-CHANGEME-" + "a1b2c3d4" * 6, "short-but-random-Q9", "a" * 64,
])
def test_a8_production_weak_key_has_security_error(settings, key):
    settings.DEBUG = False
    settings.SECRET_KEY = key
    errors = [message for message in run_checks(tags=[Tags.security]) if message.id == "accounts.E004"]
    assert len(errors) == 1 and isinstance(errors[0], Error)
    assert key not in errors[0].msg


@pytest.mark.parametrize(("debug", "key"), [
    (True, "dev-insecure-change-me"), (False, "48d805fc006ecf8525cbd76c87aff391"),
])
def test_a8_development_or_random_production_key_passes(settings, debug, key):
    settings.DEBUG = debug
    settings.SECRET_KEY = key
    assert not any(message.id == "accounts.E004" for message in run_checks(tags=[Tags.security]))


@pytest.mark.parametrize("state", [{"access_status": "suspended"}, {"is_active": False}])
def test_t1b_p10_import_refuses_ineligible_superadmin_before_upload(state, monkeypatch):
    actor = User.objects.create_superuser(username="fx-k-import-actor", password="unused")
    User.objects.filter(pk=actor.pk).update(**state)
    command_path = "apps.backup.management.commands.import_backup_archive"
    uploaded = []
    monkeypatch.setattr(command_path + ".validate_import_preflight",
                        lambda **kwargs: SimpleNamespace(manifest={}, archive_sha256="a" * 64))
    monkeypatch.setattr(command_path + ".import_disaster_archive", lambda *args, **kw: uploaded.append(args))

    with pytest.raises(CommandError, match="^The importing principal must be an existing superadmin[.]$"):
        call_command("import_backup_archive", username=actor.username, encrypted_file="unused.age",
                     bundle="unused.bundle", manifest="unused.json", continuity_secrets="unused-secrets", stdout=StringIO())
    assert uploaded == []


def test_id14_public_loan_lists_use_exact_count_visibility():
    makerspace = make_space("fx-k-public-loan-stats")
    for index, (mode, show_count) in enumerate([
        (PublicAvailabilityMode.EXACT_COUNT, True),
        (PublicAvailabilityMode.EXACT_COUNT, False),
        (PublicAvailabilityMode.STATUS_ONLY, True),
        (PublicAvailabilityMode.HIDDEN, True),
    ]):
        product = make_product(makerspace, f"Tool {index}", show_public_count=show_count,
                               public_availability_mode=mode, available_quantity=4, issued_quantity=1)
        make_request_item(makerspace, product, f"fx-k-stats-{index}")

    client = APIClient()
    url = public_stats_url(makerspace)
    response = client.get(url)

    assert response.status_code == 200, response.data
    assert response.data["hardware"]["most_popular"] == [
        {"name": "Tool 0", "times_lent": 1, "total_quantity_lent": 1},
    ]
    assert [loan["item_name"] for loan in response.data["current_loans"]] == ["Tool 0"]

    from apps.inventory.models import InventoryProduct

    InventoryProduct.objects.filter(makerspace=makerspace, name="Tool 0").update(show_public_count=False)
    concealed = client.get(url)
    assert concealed.status_code == 200
    assert concealed.data["hardware"]["most_popular"] == []
    assert concealed.data["current_loans"] == []


def test_p3_8_capped_claim_presence_retry_reuses_the_session(settings):
    settings.MEMBER_CLAIM_SESSION_TTL_SECONDS = 10 * 60
    settings.CORS_ALLOWED_ORIGINS = ["http://localhost:5000"]
    harness = redeemed_claim("fx-k-presence-cap")

    first = start_claim_presence(harness, 60)
    second = start_claim_presence(harness, 60)

    assert first.expires_at == harness.claim.absolute_expires_at
    assert first.expires_at - first.started_at < timedelta(minutes=60)
    assert second.pk == first.pk
    assert PresenceSession.objects.filter(created_via_claim_session=harness.claim).count() == 1
    assert AuditLog.objects.filter(action="presence.started", makerspace=harness.space).count() == 1


def test_id4_pending_verifications_are_scoped_and_keep_module_off_refusal():
    first, other = space("fx-k-verification-list"), space("fx-k-verification-foreign")
    delegate = member(first, "fx-k-verifier", can_verify=True)
    target = member(first, "fx-k-verification-target")
    member(first, "fx-k-verified", verified_at=timezone.now())
    member(first, "fx-k-revoked", status="revoked")
    member(other, "fx-k-foreign")
    client = token_client(delegate.user)
    url = reverse("member-verification", args=[first.pk])

    pending = client.get(url)
    assert pending.status_code == 200, pending.data
    assert pending.data == {"count": 1, "next": None, "previous": None, "results": [{
        "membership_id": target.pk, "display_name": target.user.display_name or target.user.username,
        "username": target.user.username,
    }]}
    foreign = client.get(reverse("member-verification", args=[other.pk]))
    assert foreign.status_code == 404
    assert foreign.data["code"] == "not_found"
    disable_module(first, "membership")
    off = client.get(url)
    assert off.status_code == 404
    assert (off.data["code"], off.data["module"]) == ("module_disabled", "membership")


def test_p4_7_native_pending_charge_has_no_web_checkout_availability():
    payment = Payment(
        makerspace_id=7, status=Payment.Status.PENDING,
        online_rail=Payment.OnlineRail.NATIVE_PAYMENT_INTENT, subject_type=Payment.SubjectType.LOAN_DEPOSIT,
    )
    serializer = MemberPaymentSerializer(context={"payment_rails": {(7, payment.subject_type): True},
                                                   "cancelled_pending_payment_ids": set()})
    assert serializer.get_continue_in_app(payment) is True
    assert serializer.get_online_payment_available(payment) is False
    assert serializer.get_checkout_url(payment) == ""
    native = MemberPaymentSerializer(context={**serializer.context, "native_session": True})
    assert native.get_online_payment_available(payment) is True


def test_p5_8_platform_payload_exposes_connect_without_makerspaces(settings):
    settings.PLATFORM_DOMAIN_SUFFIX = ".example.test"
    settings.INFRA_HOSTS = {"api.example.test"}
    settings.ALLOWED_HOSTS = ["api.example.test"]
    root = platform("fx-k-empty-platform")
    api = APIClient()
    force_recent_authenticate(api, root)

    response = api.get("/api/v1/auth/me", HTTP_HOST="api.example.test")

    assert response.status_code == 200, response.content
    assert response.data.get("code") is None
    assert response.data["makerspaces"] == []
    assert response.data["platform_stripe_connect_available"] is True

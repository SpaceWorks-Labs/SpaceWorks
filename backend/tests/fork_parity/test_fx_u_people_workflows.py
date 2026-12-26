from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.contrib import admin
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from tests.accounts.test_join_d_profile_photo import objects, person, stage  # noqa: F401
from tests.accounts.test_passkey_rp_id import origins  # noqa: F401
from tests.events.checkin_helpers import make_member
from tests.fork_parity.test_fx_u_people import _operator
from tests.makerspaces.test_membership_renewal_automation import renewal_setup  # noqa: F401
from tests.managed_hosting.test_billing_notifications import billing_world  # noqa: F401
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def test_disabled_person_skips_renewal_until_reenabled(renewal_setup):
    from apps.makerspaces.membership_plan_services import run_membership_renewals
    from apps.payments.models import Payment

    _, _, membership, _, term = renewal_setup
    now = term.ends_at - timedelta(days=1)
    User.objects.filter(pk=membership.user_id).update(is_active=False)
    assert run_membership_renewals(now=now)["skipped"] == 1
    assert not Payment.objects.filter(subject_type="membership_term", subject_id=term.pk).exists()
    term.refresh_from_db()
    assert term.status == "active" and term.renewal_payment_id is None
    User.objects.filter(pk=membership.user_id).update(is_active=True)
    assert run_membership_renewals(now=now)["charged"] == 1
    assert Payment.objects.filter(subject_type="membership_term", subject_id=term.pk).count() == 1


def test_profile_finalize_replays_without_replacing_or_deleting_the_promoted_object(
    person, objects, django_capture_on_commit_callbacks,
):
    from apps.accounts.models_profile_photo import AccountProfilePhoto

    key = stage(person, objects)
    client = authenticated_client(person)
    url = reverse("member-profile-photo")
    body = {"object_key": key, "consent": True, "consent_version": "2026-12", "consent_locale": "en"}
    with django_capture_on_commit_callbacks(execute=True):
        assert client.put(url, body, format="json").status_code == 200
    original = objects[key]
    with django_capture_on_commit_callbacks(execute=True):
        response = client.put(url, body, format="json")
        assert response.status_code == 200 and response.data["has_photo"] is True
    assert objects == {key: original}
    assert AccountProfilePhoto.objects.filter(user=person, object_key=key).count() == 1
    assert AuditLog.objects.filter(actor=person, action="account.profile_photo_updated").count() == 1


def test_staff_grant_rechecks_restricted_target_under_lock():
    from apps.makerspaces.staff_role_grants import grant_staff_role

    space = Makerspace.objects.create(name="Staff grant", slug="fx-u-staff-grant")
    user = make_member(space, "fx-u-restricted-target")
    User.objects.filter(pk=user.pk).update(access_status="restricted")
    with pytest.raises(ValidationError) as refusal:
        grant_staff_role(makerspace=space, user=user, roles=[space.roles.get(slug="inventory_manager")],
                         actor=_operator())
    assert refusal.value.status_code == 400 and refusal.value.get_codes() == {"user": "invalid"}
    assert not MakerspaceMembership.staff_tracks.filter(user=user, makerspace=space).exists()
    assert not AuditLog.objects.filter(makerspace=space, action="staff_role.granted").exists()


def test_repeat_staff_invite_has_one_open_link_and_one_email(settings, monkeypatch):
    from cryptography.fernet import Fernet
    from apps.accounts.models import StaffInvitation
    from apps.accounts.services_staff_invitations import issue
    from apps.accounts.staff_invitation_delivery import deliver
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, LIVE_FEATURES, live_space

    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    space = live_space("fx-u-staff-invites", MODULE_KEYS, features=[*LIVE_FEATURES, "staff.invitations"])
    operator = _operator()
    mail = Mock(return_value=SimpleNamespace(status="sent"))
    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", mail)
    monkeypatch.setattr("apps.integrations.invite_chat.dispatch_invite_chat", Mock())
    monkeypatch.setattr("apps.accounts.staff_invitation_delivery._tell_rooms", Mock())
    for email in ("Invitee@Example.test", "invitee@example.test"):
        row, raw = issue(operator, space.pk, email=email, roles=["inventory_manager"])
        deliver(row, raw)
    assert StaffInvitation.objects.filter(makerspace=space, revoked_at=None, accepted_at=None).count() == 1
    assert mail.call_count == 1
    assert AuditLog.objects.filter(makerspace=space, action="staff_invitation.sent").count() == 1


def test_personal_retry_reuses_slack_quota_in_both_counters(monkeypatch):
    from apps.integrations.models import DailyNotificationCounter
    from apps.integrations.models_endpoints import ChannelConfiguration
    from apps.integrations.notification_quotas import reserve
    from apps.makerspaces import limits
    from tests.integrations.reconciliation_helpers import delivery

    space = Makerspace.objects.create(name="Personal quota", slug="fx-u-personal-quota")
    user = User.objects.create_user("fx-u-slack-recipient")
    config = ChannelConfiguration.objects.create(makerspace=space, channel="slack", provider="slack",
                                                  quotas={"daily_limit": 2})
    monkeypatch.setattr(limits, "resource_limit", lambda _space, channel: 2 if channel == "slack" else None)
    original = delivery(space, user, channel="slack", number=30)
    second = delivery(space, user, channel="slack", number=31)
    assert reserve(original) and reserve(original) and reserve(second)
    assert DailyNotificationCounter.objects.get(makerspace=space, channel="slack").count == 2
    config.refresh_from_db()
    assert config.usage["total"] == 2 and config.usage["recipients"][str(user.pk)] == 2


def test_retry_rechecks_room_quota_and_legacy_quota_refusals_do_not_disable_room(monkeypatch):
    from apps.integrations.delivery_services import retry_delivery
    from apps.integrations.destination_health import dead
    from apps.integrations.models import DailyNotificationCounter, NotificationDeliveryLog
    from apps.integrations.models_destinations import NotificationDestination
    from apps.makerspaces import limits
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

    space = live_space("fx-u-room-quota", MODULE_KEYS)
    room = NotificationDestination.objects.create(makerspace=space, channel="telegram", label="Room",
                                                   telegram_chat_id="-10023")
    monkeypatch.setattr(limits, "resource_limit", lambda _space, channel: 1 if channel == "telegram" else None)
    assert limits.reserve_notification_quota(space, "telegram")
    failed = [
        NotificationDeliveryLog.objects.create(
            makerspace=space, destination=room, channel="telegram", status="failed", feature="members",
            event="test", error="Daily telegram notification limit reached for this space.",
        )
        for _ in range(5)
    ]
    assert not dead(room)
    with pytest.raises(ValidationError) as refusal:
        retry_delivery(_operator(), failed[-1])
    assert refusal.value.status_code == 400 and refusal.value.detail["code"] == "notification_quota_exceeded"
    assert DailyNotificationCounter.objects.get(makerspace=space, channel="telegram").count == 1
    failed[-1].refresh_from_db()
    assert (failed[-1].status, failed[-1].retry_generation) == ("failed", 0)


def test_room_label_only_put_leaves_an_inactive_destination_inactive():
    from apps.integrations.models_destinations import NotificationDestination
    from tests.accounts.account_factories import make_staff
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

    space = live_space("fx-u-room-update", MODULE_KEYS)
    room = NotificationDestination.objects.create(makerspace=space, channel="telegram", label="Old",
                                                   telegram_chat_id="-10023", is_active=False)
    client = authenticated_client(make_staff(space, username="fx-u-room-manager", role_slug="space_manager"))
    url = reverse("admin-notification-destination-detail", args=[space.pk, room.pk])
    response = client.put(url, {"label": "New"}, format="json")
    assert response.status_code == 200 and response.data["is_active"] is False
    changed = client.put(url, {"channel": "telegram", "label": "New", "is_active": True}, format="json")
    assert changed.status_code == 200 and changed.data["is_active"] is True
    meta = AuditLog.objects.filter(makerspace=space, action="notification.destination_updated").latest("pk").meta
    assert (meta["is_active_before"], meta["is_active_after"]) == (False, True)


def test_configuration_disabled_stops_an_explicit_room_send_before_quota(monkeypatch):
    from apps.integrations.dispatch_destination import deliver_text_to_destination
    from apps.integrations.models_destinations import NotificationDestination
    from apps.integrations.models_endpoints import ChannelConfiguration
    from apps.makerspaces import limits
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

    space = live_space("fx-u-room-disabled", MODULE_KEYS)
    room = NotificationDestination.objects.create(makerspace=space, channel="telegram", label="Room",
                                                   telegram_chat_id="-102", is_active=True)
    ChannelConfiguration.objects.create(makerspace=space, channel="telegram", provider="telegram",
                                        enabled=True, room_enabled=False)
    quota, send = Mock(), Mock()
    monkeypatch.setattr(limits, "reserve_notification_quota", quota)
    monkeypatch.setattr("apps.integrations.telegram.send_message", send)
    assert deliver_text_to_destination(space, room, text="Test", feature="members", event="escalation", reference="1") == (
        False, "notification_channel_configuration_disabled",
    )
    quota.assert_not_called()
    send.assert_not_called()


def test_new_whatsapp_delivery_replaces_an_expired_probe():
    from apps.integrations.messaging.correlation import claim_canonical_probe
    from apps.integrations.messaging.locks import lock_whatsapp_sender
    from apps.integrations.models import MessagingRecipientCorrelation
    from apps.integrations.models_contract import NotificationDelivery
    from apps.integrations.reminder_routing import lock_delivery_envelopes
    from django.db import transaction
    from tests.integrations.reconciliation_helpers import delivery

    space = Makerspace.objects.create(name="Probe expiry", slug="fx-u-probe")
    user = User.objects.create_user("fx-u-probe-recipient")
    sender_key, phone_hash = "meta:fx-u-probe", "a" * 64
    old = delivery(space, user, channel="whatsapp", number=40, state="held",
                   sender_key=sender_key, recipient_phone_hash=phone_hash)
    new = delivery(space, user, channel="whatsapp", number=41,
                   sender_key=sender_key, recipient_phone_hash=phone_hash)
    probe = MessagingRecipientCorrelation.objects.create(
        channel="whatsapp", sender_key=sender_key, phone_hash=phone_hash, state="probing",
        probe_notification_delivery=old, probe_started_at=timezone.now() - timedelta(hours=73),
    )
    with transaction.atomic():
        lock_whatsapp_sender(sender_key)
        lock_delivery_envelopes(NotificationDelivery.objects.filter(pk=new.pk))  # as both callers do
        assert claim_canonical_probe(new) == "probe"
    probe.refresh_from_db()
    assert probe.probe_notification_delivery_id == new.pk
    assert AuditLog.objects.filter(makerspace=space, action="messaging.probe_expired").count() == 1


def test_escalation_records_room_failure_and_continues(monkeypatch):
    from apps.integrations.models_destinations import NotificationDestination
    from apps.notifications import escalation

    space = Makerspace.objects.create(name="Escalation", slug="fx-u-escalation")
    room = NotificationDestination.objects.create(makerspace=space, channel="telegram", label="Room",
                                                   telegram_chat_id="-10023")
    monkeypatch.setattr(escalation, "_rooms", lambda _: [room])
    monkeypatch.setattr("apps.integrations.dispatch_destination.deliver_text_to_destination",
                        Mock(side_effect=RuntimeError("private transport data")))
    assert escalation.escalate(space, {"event_key": uuid4(), "feature": "members", "event": "test"})
    meta = AuditLog.objects.get(makerspace=space, action="notification.escalated").meta
    assert (meta["attempted"], meta["failed"], meta["rooms"]) == (1, 1, 0)
    assert meta["failure_codes"] == {"notification_delivery_failed:RuntimeError": 1}


def test_organization_suspension_refuses_redemption_and_grant_increase():
    from apps.accounts import rbac
    from apps.organizations import services_governance, services_invitations
    from apps.organizations.exceptions import OrganizationConflict
    from apps.organizations.models import Organization, OrganizationMembership

    organization = Organization.objects.create(name="Governed", slug="fx-u-governed")
    actor = _operator()
    invitee = User.objects.create_user("fx-u-org-invitee", email_verified_at=timezone.now())
    holder = User.objects.create_user("fx-u-org-holder")
    member = OrganizationMembership.objects.create(organization=organization, user=holder)
    invite, token = services_invitations.create_invitation(
        organization, actor=actor, governance_actions=[], granted_actions=[rbac.Action.MANAGE_EVENTS],
    )
    Organization.objects.filter(pk=organization.pk).update(review_status="suspended")
    with pytest.raises(OrganizationConflict) as redeem:
        services_invitations.redeem_invitation(token, actor=invitee)
    with pytest.raises(OrganizationConflict) as grant:
        services_governance.update_membership(organization, member.pk, actor=actor,
                                             granted_actions=[rbac.Action.MANAGE_EVENTS])
    for refusal in (redeem.value, grant.value):
        assert refusal.status_code == 409 and refusal.detail["code"] == "organization_not_approved"
    invite.refresh_from_db()
    member.refresh_from_db()
    assert invite.redeemed_at is None and member.granted_actions == []


def test_organization_grant_audit_includes_additions_and_removals():
    from apps.accounts import rbac
    from apps.organizations import governance, services_governance
    from apps.organizations.models import Organization, OrganizationMembership

    organization = Organization.objects.create(name="Grant diffs", slug="fx-u-grant-diffs")
    member = OrganizationMembership.objects.create(organization=organization,
        user=User.objects.create_user("fx-u-grant-target"), granted_actions=[rbac.Action.MANAGE_EVENTS])
    services_governance.update_membership(organization, member.pk, actor=_operator(),
        governance_actions=[governance.MANAGE_ORGANIZATION_PROFILE], granted_actions=[rbac.Action.EDIT_INVENTORY])
    meta = AuditLog.objects.get(action="organization.membership_updated", target_id=str(member.pk)).meta
    assert meta["grant_changes"] == {
        "governance_actions": {"added": [governance.MANAGE_ORGANIZATION_PROFILE], "removed": []},
        "granted_actions": {"added": [rbac.Action.EDIT_INVENTORY], "removed": [rbac.Action.MANAGE_EVENTS]},
    }


def test_organization_invitation_replay_keeps_the_bearer_one_time(django_capture_on_commit_callbacks, monkeypatch):
    from apps.organizations import services_invitations
    from apps.organizations.models import Organization

    organization = Organization.objects.create(name="Invitation replay", slug="fx-u-invite-replay")
    mail = Mock()
    monkeypatch.setattr("apps.organizations.invitation_delivery.send", mail)
    values = {"actor": _operator(), "governance_actions": [], "granted_actions": [],
              "invitee_email": "fx-u-invitee@example.test", "operation_key": "replay-org-invitation"}
    with django_capture_on_commit_callbacks(execute=True):
        first, token = services_invitations.create_invitation(organization, **values)
        replay, redacted = services_invitations.create_invitation(organization, **values)
    assert replay.pk == first.pk and token and redacted == ""
    assert organization.invitations.count() == 1
    mail.assert_called_once()


def test_quiz_submit_observes_an_archive_committed_before_the_lock(monkeypatch):
    from apps.forms_quiz import services_attempts, services_quiz
    from apps.forms_quiz.models import Quiz, QuizAttempt
    from tests.accounts.account_factories import make_staff
    from tests.forms_quiz.test_quiz_endpoints import FEATURES, MODULE_KEYS, live_space, schema

    space = live_space("fx-u-quiz-race", MODULE_KEYS, features=FEATURES)
    staff = make_staff(space, username="fx-u-quiz-race-manager")
    user = make_member(space, "fx-u-quiz-race-member")
    quiz = services_quiz.create_quiz(staff, space, title="Laser safety", schema=schema())
    original = services_attempts.require_membership_feature_locked

    def archive_before_read(*args):
        Quiz.objects.filter(pk=quiz.pk).update(archived_at=timezone.now())
        return original(*args)

    monkeypatch.setattr(services_attempts, "require_membership_feature_locked", archive_before_read)
    with pytest.raises(NotFound) as refusal:
        services_attempts.submit_attempt(user, quiz, {"c1": {"option_id": "b"}, "y1": True})
    assert refusal.value.status_code == 404 and refusal.value.get_codes() == "not_found"
    assert not QuizAttempt.objects.filter(quiz=quiz).exists()


def test_malformed_grouping_keys_refuse_the_entire_update():
    from apps.groupings.serializers import MemberGroupingsWriteSerializer

    serializer = MemberGroupingsWriteSerializer(data={"values": {"3": 9, "²": 4}})
    with pytest.raises(ValidationError) as refusal:
        serializer.is_valid(raise_exception=True)
    assert refusal.value.status_code == 400 and refusal.value.get_codes() == {"values": ["invalid_dimension_id"]}


def test_grouping_batch_does_not_keep_its_first_write_after_a_later_refusal():
    from apps.groupings import services
    from apps.groupings.models import MembershipGroupingValue
    from tests.accounts.account_factories import make_staff
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, LIVE_FEATURES, live_space

    space = live_space("fx-u-grouping-batch", MODULE_KEYS, features=[*LIVE_FEATURES, "membership.groupings"])
    manager = make_staff(space, username="fx-u-grouping-manager")
    person = make_member(space, "fx-u-grouping-batch-member")
    membership = MakerspaceMembership.objects.get(makerspace=space, user=person)
    region = services.create_dimension(manager, space, name="Region")
    north = services.create_value(manager, region, name="North")
    url = reverse("admin-membership-groupings", args=[space.pk, membership.pk])
    response = authenticated_client(manager).put(url, {"values": {str(region.pk): north.pk, "99999": 1}}, format="json")
    assert response.status_code == 400 and response.data["code"] == "grouping_dimension_missing"
    assert not MembershipGroupingValue.objects.filter(membership=membership).exists()
    assert not AuditLog.objects.filter(makerspace=space, action="membership.grouping_changed").exists()


def test_unicode_item_id_uses_typed_eligibility_validation():
    from apps.groupings import eligibility_schema, eligibility_services

    area, prefix = next(iter(eligibility_schema.ITEM_PREFIX.items()))
    with pytest.raises(eligibility_schema.EligibilityError) as refusal:
        eligibility_services._item_key(area, f"{prefix}:²")
    assert refusal.value.status_code == 400 and refusal.value.detail["code"] == "eligibility_invalid"
    assert set(refusal.value.detail) == {"item_key", "code"}


def test_member_answer_copy_failure_records_a_redacted_audit_and_keeps_membership(monkeypatch):
    from django.db import IntegrityError
    from apps.member_answers import hooks

    space = Makerspace.objects.create(name="Answer copy", slug="fx-u-answer-copy")
    member = make_member(space, "fx-u-answer-copy-person")
    membership = MakerspaceMembership.objects.get(makerspace=space, user=member)
    monkeypatch.setattr(hooks.store, "record_from_request", Mock(side_effect=IntegrityError("private answer data")))
    assert hooks.copy_request_answers(membership, None, source="request") == []
    row = AuditLog.objects.get(action="membership.answers_copy_failed", makerspace=space)
    assert row.meta == {"source": "request", "error_class": "IntegrityError"}
    membership.refresh_from_db()
    assert membership.status == "active"


def test_failed_member_details_notification_consumes_no_round(monkeypatch):
    from apps.integrations.notify import NotificationResult
    from apps.member_answers.models import MemberDetailsReminder
    from apps.member_answers.reminders import claim_round

    space = Makerspace.objects.create(name="Answer reminder", slug="fx-u-answer-reminder")
    person = make_member(space, "fx-u-answer-reminder-person")
    member = MakerspaceMembership.objects.get(makerspace=space, user=person)
    notify = Mock(side_effect=[None, NotificationResult(True)])
    monkeypatch.setattr("apps.member_answers.notifications.notify_needed", notify)
    now = timezone.now()
    assert claim_round(space, member, now) is None
    assert not MemberDetailsReminder.objects.filter(membership=member).exists()
    assert claim_round(space, member, now).sent_count == 1
    assert claim_round(space, member, now) is None
    assert notify.call_count == 2


def test_hosting_links_can_be_reissued_after_mail_failure(settings, monkeypatch, django_capture_on_commit_callbacks):
    from django.http import Http404
    from apps.hosting_requests import notifications, tokens, workflow
    from apps.hosting_requests.admin import HostingRequestAdmin
    from apps.hosting_requests.models import HostingRequest
    from apps.integrations.models import EmailLog
    from tests.accounts.reauth_helpers import force_recent_authenticate, session_token
    from rest_framework.test import APIClient

    settings.PUBLIC_SPACE_REQUESTS_ENABLED = True
    operator = _operator()
    row = HostingRequest.objects.create(space_name="Resend test", applicant_email="fx-u-link@example.test",
                                        status=HostingRequest.Status.SUBMITTED, verified_at=timezone.now())
    attempt = Mock(side_effect=RuntimeError("private details"))
    monkeypatch.setattr(notifications, "dispatch_email", attempt)
    schedule = Mock(wraps=notifications.schedule_changes_requested)
    monkeypatch.setattr(notifications, "schedule_changes_requested", schedule)
    with django_capture_on_commit_callbacks(execute=True):
        updated = workflow.request_changes(operator, row.pk, "Please answer the location question.")
    assert HostingRequestAdmin(HostingRequest, admin.site).link_delivery_status(row) == "Failed"
    previous_digest = updated.access_token_digest
    previous_token = schedule.call_args.args[1]
    assert not EmailLog.objects.filter(source_id=row.pk).exclude(text_body="").exists()
    client = APIClient()
    url = reverse("admin-platform-hosting-request-resend-link", args=[row.pk])
    if settings.PLATFORM_STAFF_ORIGINS:
        client.credentials(HTTP_ORIGIN=settings.PLATFORM_STAFF_ORIGINS[0])
    client.force_authenticate(user=operator, token=session_token(operator))
    denied = client.post(url)
    assert (denied.status_code, denied.json()["code"]) == (403, "recent_reauth_required")
    row.refresh_from_db()
    assert row.access_token_digest == previous_digest and attempt.call_count == 1

    force_recent_authenticate(client, operator)
    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(url)
    assert (response.status_code, response.content) == (204, b"")
    row.refresh_from_db()
    raw = schedule.call_args.args[1]
    assert row.access_token_digest == tokens.digest(raw) != previous_digest
    with pytest.raises(Http404):
        workflow.open_by_token(previous_token)
    assert attempt.call_count == 2
    assert not EmailLog.objects.filter(source_id=row.pk).exclude(text_body="").exists()
    assert AuditLog.objects.filter(action="hosting_request.link_resent", target_id=str(row.pk)).count() == 1


def test_expired_hosting_invitations_leave_room_for_a_public_request(monkeypatch):
    from apps.hosting_requests import notifications, workflow
    from apps.hosting_requests.models import HostingRequest
    from tests.hosting_requests.helpers import payload

    old = timezone.now() - timedelta(days=1)
    for index in range(3):
        HostingRequest.objects.create(applicant_email="ada@example.test", space_name=f"Old invite {index}",
            status=HostingRequest.Status.INVITED, source=HostingRequest.Source.INVITED,
            inviter_kind=HostingRequest.InviterKind.ORGANIZATION, invite_expires_at=old)
    verify = Mock()
    monkeypatch.setattr(notifications, "schedule_verify", verify)
    result = workflow.create_public_capped(payload())
    assert result is not None and result[0].status == HostingRequest.Status.PENDING_VERIFICATION
    assert verify.call_count == 1


def test_invoice_operation_replay_creates_one_invoice_and_one_issued_notice(billing_world):
    from apps.integrations.models import EmailLog
    from apps.managed_hosting.models import HostingInvoice
    from apps.managed_hosting.billing_notices import ACTION

    world = billing_world
    client = authenticated_client(world.operator)
    url = reverse("admin-platform-hosting-invoices")
    body = {"makerspace_id": world.space.pk, "description": "Replay invoice", "amount_minor": 5000,
            "currency": "USD", "due_on": str(timezone.localdate())}
    first = client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="fx-u-billing")
    replay = client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="fx-u-billing")
    assert first.status_code == replay.status_code == 201
    assert first.data["id"] == replay.data["id"]
    assert HostingInvoice.objects.filter(makerspace=world.space, description=body["description"]).count() == 1
    receipt = AuditLog.objects.get(action=ACTION, target_id=str(first.data["id"]), meta__kind="issued")
    assert EmailLog.objects.filter(source_id=receipt.pk, event="hosting_invoice_issued",
                                   recipient=world.manager).count() == 1
    changed = client.post(url, {**body, "amount_minor": 5500}, format="json", HTTP_IDEMPOTENCY_KEY="fx-u-billing")
    assert changed.status_code == 409 and changed.data["code"] == "idempotency_conflict"


def test_passkey_remove_audit_identifies_one_of_two_credentials(origins):
    from django.utils.crypto import salted_hmac
    from apps.accounts.models_webauthn import WebAuthnCredential
    from tests.accounts.test_passkey_rp_id import register, session

    user = User.objects.create_user("fx-u-passkeys", password="Fixture passkey password 137!")
    register(user)
    register(user)
    first, second = WebAuthnCredential.objects.filter(user=user).order_by("pk")
    response = session(user).delete(f"/api/v1/auth/passkeys/{first.pk}")
    assert response.status_code == 200
    removed = AuditLog.objects.get(actor=user, action="auth.passkey_removed")
    assert removed.meta == {
        "credential_hash": salted_hmac("passkey.credential", first.credential_id, algorithm="sha256").hexdigest(),
        "name": first.name, "aaguid": first.aaguid, "rp_id": first.rp_id,
    }
    assert WebAuthnCredential.objects.filter(user=user).values_list("pk", flat=True).get() == second.pk


def test_merging_a_duplicate_community_membership_cancels_its_term_and_debt(renewal_setup):
    from django.db import transaction
    from apps.accounts import account_merge_walk
    from apps.core.lock_order import lock_makerspace
    from apps.makerspaces.membership_renewal_charges import raise_renewal
    from apps.payments.models import Payment

    space, _, loser, _, term = renewal_setup
    survivor = make_member(space, "fx-u-surviving")
    assert raise_renewal(term) == "charged"
    charge = Payment.objects.get(makerspace=space, subject_type="membership_term", subject_id=term.pk)
    plan = account_merge_walk.plan(loser.user_id, survivor.pk)
    planned = plan[("makerspaces.MakerspaceMembership", "user_id")]["pending_charge_cancellations"]
    assert [item["id"] for item in planned] == [str(charge.pk)]
    with transaction.atomic():
        lock_makerspace(space.pk, role="write")  # as the merge does before it walks the rows
        assert account_merge_walk.revoke_loser(MakerspaceMembership, loser, actor=survivor)
    term.refresh_from_db()
    charge.refresh_from_db()
    loser.refresh_from_db()
    assert (loser.status, term.status, charge.status) == ("revoked", "cancelled", Payment.Status.CANCELED)
    assert AuditLog.objects.filter(action="membership.revoked", target_id=str(loser.pk)).count() == 1


def test_control_organization_forms_refuse_stale_standing_and_grant_versions(monkeypatch):
    from django.core.exceptions import PermissionDenied
    from django.test import RequestFactory
    from apps.organizations.admin_memberships import OrganizationMembershipAdmin
    from apps.organizations.admin_organizations import OrganizationAdmin
    from apps.organizations.models import Organization, OrganizationMembership

    organization = Organization.objects.create(name="Old name", slug="fx-u-org-stale")
    member = OrganizationMembership.objects.create(organization=organization,
        user=User.objects.create_user("fx-u-org-stale-member"))
    old_org = organization.updated_at.isoformat()
    old_member = member.updated_at.isoformat()
    Organization.objects.filter(pk=organization.pk).update(review_status="suspended", updated_at=timezone.now())
    OrganizationMembership.objects.filter(pk=member.pk).update(status="suspended", updated_at=timezone.now())
    request = RequestFactory().post("/control/")
    request.user = _operator()
    organization.name = "Edited name"
    monkeypatch.setattr("apps.organizations.admin_memberships.require_recent_reauth", Mock())
    with pytest.raises(PermissionDenied) as org_refusal:
        OrganizationAdmin(Organization, admin.site).save_model(
            request, organization, SimpleNamespace(cleaned_data={"edit_version": old_org}, changed_data=["name"]), True,
        )
    with pytest.raises(PermissionDenied) as member_refusal:
        OrganizationMembershipAdmin(OrganizationMembership, admin.site).save_model(
            request, member, SimpleNamespace(cleaned_data={"edit_version": old_member}), True,
        )
    for refusal in (org_refusal.value, member_refusal.value):
        assert refusal.__cause__.status_code == 409
        assert refusal.__cause__.detail["code"] == "organization_conflict"
    organization.refresh_from_db()
    member.refresh_from_db()
    assert (organization.review_status, member.status, organization.name) == ("suspended", "suspended", "Old name")


def test_smart_group_in_live_eligibility_cannot_be_archived():
    from apps.groupings.models import SmartGroup
    from apps.groupings.models_eligibility import EligibilityPolicy
    from apps.groupings.smart_services import SmartGroupInUse, set_smart_group_archived
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, LIVE_FEATURES, live_space

    space = live_space("fx-u-group-used", MODULE_KEYS, features=[*LIVE_FEATURES, "membership.groupings"])
    group = SmartGroup.objects.create(makerspace=space, name="In use", definition={"all": []})
    EligibilityPolicy.objects.create(makerspace=space, area="loan", rule={
        "audience": "smart_group", "smart_group_id": group.pk,
    })
    with pytest.raises(SmartGroupInUse) as refusal:
        set_smart_group_archived(_operator(), group, True)
    assert refusal.value.status_code == 409 and refusal.value.detail["code"] == "smart_group_in_use"
    group.refresh_from_db()
    assert group.archived_at is None


def test_smart_group_with_a_purged_plan_evaluates_to_an_empty_set():
    from apps.groupings import smart
    from apps.groupings.models import SmartGroup

    space = Makerspace.objects.create(name="Purged plan", slug="fx-u-group-purged")
    user = make_member(space, "fx-u-group-member")
    member = MakerspaceMembership.objects.get(user=user, makerspace=space)
    group = SmartGroup.objects.create(makerspace=space, name="Missing plan",
        definition={"field": "plan", "op": "in", "value": [99999]})
    assert smart.evaluate(group, member) is False
    assert smart.matches_ids(group, space) == set()


def test_programme_join_routes_conceal_a_suspended_or_unpublished_organization():
    from apps.organizations.models import Organization
    from tests.card_designs.flow_cd_world import pair, send
    from tests.id_programmes.test_flow_ip_routes import _world

    w = _world("fx-u-idp-hidden")
    url = {"slug": w.org.slug, "programme_slug": w.prog.slug}
    for flags in (
        {"public_profile_enabled": True, "review_status": "suspended"},
        {"public_profile_enabled": False, "review_status": "approved"},
    ):
        Organization.objects.filter(pk=w.org.pk).update(**flags)
        response = send(w.mem, "public-id-programme-join", url, {"answers": {}})
        assert pair(response) == (404, "not_found")
    assert not w.prog.cards.filter(user=w.mem).exists()


def test_programme_updates_refuse_invalid_days_and_duplicate_creation():
    from apps.card_designs.models import CardDesign
    from apps.id_programmes import services
    from tests.id_programmes.test_flow_ip_routes import _world

    w = _world("fx-u-idp-validation")
    with pytest.raises(ValidationError) as days:
        services.update(w.sm, w.prog, {"validity_mode": "days", "validity_days": 5000})
    assert days.value.status_code == 400 and days.value.get_codes() == {"validity_days": "invalid_validity_days"}
    row = services.update(w.sm, w.prog, {"validity_mode": "days", "validity_days": 3650})
    assert row.validity_days == 3650
    with pytest.raises(ValidationError) as duplicate:
        services.create(w.sm, w.org, w.space, {"name": w.prog.name})
    assert duplicate.value.status_code == 400 and duplicate.value.get_codes() == {"name": "duplicate_name"}
    assert w.org.id_programmes.count() == 1
    assert CardDesign.objects.filter(makerspace=w.space, domain="id_programme").count() == 1


def test_programme_batch_audits_cards_and_refreshes_wallets_on_renewal(monkeypatch):
    from apps.id_programmes import cards, services
    from tests.id_programmes.test_flow_ip_routes import _world

    w = _world("fx-u-idp-audit")
    programme = services.update(w.sm, w.prog, {"validity_mode": "days", "validity_days": 30})
    added = [cards.add(w.sm, programme, name=f"Number {index}", email=f"number{index}@example.test")
             for index in range(2)]
    ids = [w.card.pk, *(card.pk for card in added)]
    approved = cards.decide(w.sm, programme, "approve", ids)
    meta = AuditLog.objects.get(action="id_programme.cards_approved", target_id=str(programme.pk)).meta
    assert meta["card_ids"] == sorted(ids)
    assert meta["assigned_numbers"] == {str(card.pk): card.id_number for card in approved}
    refresh = Mock()
    monkeypatch.setattr(cards, "on_renew", refresh, raising=False)
    renewed = cards.decide(w.sm, programme, "renew", ids)
    assert len(renewed) == 3
    assert [call.args[1].pk for call in refresh.call_args_list] == sorted(ids)


def test_duplicate_host_invitation_is_redacted_and_not_resent(monkeypatch):
    from apps.hosting_requests import notifications, workflow
    from tests.hosting_requests.helpers import owned_space, space_manager

    space, _ = owned_space("fx-u-host-invite")
    actor = space_manager(space)
    send = Mock(return_value=("https://example.test/hosting/invite#opaque", "sent"))
    monkeypatch.setattr(notifications, "send_invitation", send)
    args = {"makerspace_id": space.pk, "invitee_email": "candidate@example.test", "space_name": "New space"}
    first, url, _ = workflow.create_invitation(actor, **args)
    replay, redacted, status = workflow.create_invitation(actor, **args)
    assert url and replay.pk == first.pk and redacted == "" and status == "already_created"
    send.assert_called_once()


def test_hosting_slug_allocation_recovers_from_a_unique_collision(monkeypatch):
    from apps.hosting_requests.models import HostingRequest
    from apps.space_controls import onboarding

    Makerspace.objects.create(name="First slug", slug="fx-u-collision")
    row = HostingRequest.objects.create(space_name="Another space", proposed_slug="fx-u-collision")
    real_filter, calls = Makerspace.objects.filter, []

    def racing_filter(*args, **kwargs):  # the first free-slug check races a concurrent create
        calls.append(kwargs)
        queryset = real_filter(*args, **kwargs)
        return queryset.none() if len(calls) == 1 else queryset

    monkeypatch.setattr(Makerspace.objects, "filter", racing_filter)
    created = onboarding._create_space(_operator(), row, "Another space", "fx-u-collision", allocate_slug=True)
    assert created.slug == "fx-u-collision-2"


def test_trial_sweep_prioritizes_due_trials_and_rolls_back_a_failed_restriction(billing_world, monkeypatch):
    from apps.managed_hosting import trials
    from apps.managed_hosting.models import HostingPlan, SpacePlanAssignment
    from apps.managed_hosting.models_hosting_type import SpaceHostingType
    from apps.space_controls import services_access
    from apps.space_controls.models import SpaceControlState

    now = timezone.now()
    plan = HostingPlan.objects.create(key="fx-u-trial", name="Trial")
    future_spaces = Makerspace.objects.bulk_create([
        Makerspace(name=f"Future {index}", slug=f"fx-u-trial-{index}") for index in range(201)
    ])
    SpaceHostingType.objects.bulk_create([
        SpaceHostingType(makerspace=space, hosting_type="hosted") for space in future_spaces
    ])
    SpacePlanAssignment.objects.bulk_create([
        SpacePlanAssignment(makerspace=space, plan=plan, trial_ends_at=now + timedelta(days=30))
        for space in future_spaces
    ])
    due = SpacePlanAssignment.objects.create(
        makerspace=billing_world.space, plan=plan, trial_ends_at=now - timedelta(days=1),
    )
    original = services_access.set_read_only
    monkeypatch.setattr(services_access, "set_read_only", Mock(side_effect=RuntimeError("Simulated failure")))
    assert trials.sweep(now) == {"reminded": 0, "expired": 0, "failed": 1}  # one failure never stops the other rows
    due.refresh_from_db()
    assert due.trial_expired_at is None
    monkeypatch.setattr(services_access, "set_read_only", original)
    assert trials.sweep(now) == {"reminded": 0, "expired": 1}
    assert SpaceControlState.objects.get(makerspace=billing_world.space).read_only_source == "trial_expired"


def test_grace_policy_patch_releases_overdue_read_only_and_audits_previous_values(
    billing_world, django_capture_on_commit_callbacks,
):
    from apps.managed_hosting import billing
    from apps.managed_hosting.models import HostingInvoice, PlatformHostingBillingSettings
    from apps.space_controls.models import SpaceControlState

    world = billing_world
    HostingInvoice.objects.filter(pk=world.invoice.pk).update(due_on=timezone.localdate() - timedelta(days=2))
    PlatformHostingBillingSettings.load()
    PlatformHostingBillingSettings.objects.filter(pk=1).update(grace_days=0, auto_enforce_enabled=True)
    assert billing.enforce_overdue() == 1
    client = authenticated_client(world.operator)
    with django_capture_on_commit_callbacks(execute=True):
        response = client.patch(reverse("admin-platform-hosting-billing-settings"), {"grace_days": 5}, format="json")
        assert response.status_code == 200
    assert SpaceControlState.objects.get(makerspace=world.space).read_only_at is None
    meta = AuditLog.objects.get(action="managed_hosting.billing_settings_updated").meta
    assert meta["before"] == {"grace_days": 0, "auto_enforce_enabled": True}
    assert meta["after"] == {"grace_days": 5, "auto_enforce_enabled": True}


def test_plan_reassignment_audits_the_replaced_plan_and_trial(billing_world):
    from apps.managed_hosting import plans
    from apps.managed_hosting.models import HostingPlan

    world = billing_world
    first = HostingPlan.objects.create(key="fx-u-old-plan", name="Old plan")
    second = HostingPlan.objects.create(key="fx-u-new-plan", name="New plan")
    previous = plans.assign(world.operator, world.space.pk, first.pk, trial_days=7)
    plans.assign(world.operator, world.space.pk, second.pk, trial_days=0)
    meta = AuditLog.objects.filter(action="managed_hosting.plan_assigned", makerspace=world.space).latest("pk").meta
    assert meta["previous_plan_id"] == first.pk
    assert meta["previous_trial_ends_at"] == previous.trial_ends_at.isoformat()


def test_a_switched_off_webhook_keeps_its_place_until_it_is_deleted(settings, monkeypatch):
    from cryptography.fernet import Fernet
    from apps.integrations.models_destinations import NotificationDestination
    from apps.managed_hosting import extra_quotas
    from tests.accounts.account_factories import make_staff
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    space = live_space("fx-u-webhook-quota", MODULE_KEYS)
    room = NotificationDestination(makerspace=space, channel="webhook", label="Inactive", is_active=False)
    room.set_webhook_url("https://8.8.8.8/old")
    room.set_signing_secret("test-only-signing-secret")
    room.save()
    monkeypatch.setattr(extra_quotas, "quota_limit", lambda _space, key: 1 if key == "webhook_endpoints" else None)
    client = authenticated_client(make_staff(space, username="fx-u-webhook-manager", role_slug="space_manager"))
    url, body = reverse("admin-notification-destinations", args=[space.pk]), {
        "channel": "webhook", "label": "Replacement", "webhook_url": "https://8.8.8.8/new"}
    refused = client.post(url, body, format="json")
    assert refused.status_code == 409 and refused.data["code"] == "webhook_endpoints_quota_reached"
    assert NotificationDestination.objects.filter(makerspace=space).count() == 1
    room.delete()
    assert client.post(url, body, format="json").status_code == 201
    assert client.post(url, {**body, "label": "Third"}, format="json").status_code == 409


def test_telegram_test_respects_configuration_quota_and_its_own_throttle(monkeypatch):
    from apps.integrations.models_endpoints import ChannelConfiguration
    from apps.makerspaces import limits
    from tests.accounts.account_factories import make_staff
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

    space = live_space("fx-u-telegram-test", MODULE_KEYS)
    user = make_staff(space, username="fx-u-telegram-manager", role_slug="space_manager")
    config = ChannelConfiguration.objects.create(makerspace=space, channel="telegram", provider="telegram",
                                                  enabled=True, room_enabled=False)
    reserve = Mock(return_value=False)
    send = Mock(return_value=True)
    monkeypatch.setattr(limits, "reserve_notification_quota", reserve)
    monkeypatch.setattr("apps.integrations.dispatch_channels._channel_configured", lambda *_: True)
    monkeypatch.setattr("apps.integrations.views.send_message", send)
    url = reverse("telegram-test-alert")
    client = authenticated_client(user)
    body = {"makerspace_id": space.pk, "message": "Test room send"}
    disabled = client.post(url, body, format="json")
    assert disabled.status_code == 400 and disabled.data["code"] == "notification_channel_configuration_disabled"
    reserve.assert_not_called()
    config.room_enabled = True
    config.save(update_fields=["room_enabled"])
    exhausted = client.post(url, body, format="json")
    assert exhausted.status_code == 400 and exhausted.data["code"] == "notification_quota_exceeded"
    send.assert_not_called()
    reserve.return_value = True
    for _ in range(3):
        assert client.post(url, body, format="json").status_code == 200
    throttled = client.post(url, body, format="json")
    assert throttled.status_code == 429 and throttled.data["code"] == "throttled"
    assert send.call_count == 3


def test_declined_organization_stops_counting_against_the_owners_limit(settings):
    from apps.organizations.models import Organization
    from apps.organizations.services_self_service import create_self_service

    settings.ORGANIZATION_SELF_CREATION_ENABLED = True
    settings.ORGANIZATION_SELF_CREATION_MAX_OWNED = 1
    settings.ORGANIZATION_SELF_CREATION_MAX_PER_DAY = 2
    owner = User.objects.create_user("fx-u-org-owner", email="owner@example.test", email_verified_at=timezone.now())
    first = create_self_service(owner, name="First organization", slug="fx-u-org-first")
    Organization.objects.filter(pk=first.pk).update(review_status="declined", is_active=False)
    second = create_self_service(owner, name="Second organization", slug="fx-u-org-second")
    assert second.created_by_id == owner.pk and second.pk != first.pk


def test_programme_join_rechecks_registration_after_the_public_lookup():
    from apps.id_programmes import join
    from apps.id_programmes.models import IdProgramme
    from apps.organizations.models import Organization
    from tests.id_programmes.test_flow_ip_routes import _world

    w = _world("fx-u-idp-closed")
    Organization.objects.filter(pk=w.org.pk).update(public_profile_enabled=True)
    stale = join.programme_by_slug(w.org.slug, w.prog.slug)
    IdProgramme.objects.filter(pk=w.prog.pk).update(registration_open=False)
    with pytest.raises(ValidationError) as refusal:
        join.join(w.mem, stale, answers={})
    assert refusal.value.status_code == 400 and refusal.value.get_codes() == {"detail": "invalid"}
    assert not w.prog.cards.filter(user=w.mem).exists()


@pytest.mark.parametrize("kind", ["dimension", "smart_group"])
def test_restore_cannot_exceed_an_active_grouping_cap(kind):
    from apps.groupings import services, smart_services
    from apps.groupings.models import GroupingDimension, SmartGroup
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, LIVE_FEATURES, live_space

    space = live_space("fx-u-grouping-cap", MODULE_KEYS, features=[*LIVE_FEATURES, "membership.groupings"])
    archived_at = timezone.now()
    if kind == "dimension":
        GroupingDimension.objects.bulk_create([
            GroupingDimension(makerspace=space, slug=f"test-{index}", name=f"Test {index}")
            for index in range(services.MAX_DIMENSIONS)
        ])
        old = GroupingDimension.objects.create(makerspace=space, slug="archived", name="Archived",
                                                archived_at=archived_at)
        restore, code = services.set_dimension_archived, "grouping_dimension_limit"
    else:
        SmartGroup.objects.bulk_create([
            SmartGroup(makerspace=space, name=f"Test {index}", definition={"all": []})
            for index in range(smart_services.MAX_SMART_GROUPS)
        ])
        old = SmartGroup.objects.create(makerspace=space, name="Archived", definition={"all": []},
                                        archived_at=archived_at)
        restore, code = smart_services.set_smart_group_archived, "smart_group_limit"
    with pytest.raises(services.GroupingError) as refusal:
        restore(_operator(), old, False)
    assert refusal.value.status_code == 400 and refusal.value.detail["code"] == code
    old.refresh_from_db()
    assert old.archived_at == archived_at

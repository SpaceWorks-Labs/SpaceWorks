"""D07 inventory lane A, part 5: builders for join requests, minor consent history, organization hours bank, webhook destination,
machine-type policy (state made by the REAL writers, inside `boundary_tenant_write`). Importing this module never touches the database.

* join requests: a pending application of ANOTHER person, made by `membership_services.request_membership` in a space whose admission is
  configured (`update_settings`) and whose `hold_requests` / `ask_changes` features are on; the unhold route needs a HELD one
  (`membership_join_hold.hold_request`). One applicant per route, so the three controls never share a row.
* minor consent GET: the guardian-terms publisher and a staff-recorded consent (`minors.sign_consent`) on the census profile.
* organization hours bank: the census organization linked to the space (`OrganizationMakerspace`) and the owner switch on.
* rotate-secret: a signed WEBHOOK destination (`save_destination` + `rotate_signing_secret`), bound as `destination_id`.
* destination PUT: body facts for the census (telegram) destination, so the edit is valid.
* machine-type policy GET/PUT: a stored reminder policy (`machines.policy_settings.update_policy`).
"""
JOIN_ROUTES = {"admin-membership-request-hold": "hold", "admin-membership-request-unhold": "unhold",
               "admin-membership-request-changes": "changes"}
BANK_ROUTES = {"admin-org-hours-bank", "admin-org-hours-bank-ledger", "admin-organization-hours-bank", "admin-organization-hours-ledger"}
POLICY_ROUTES = {"admin-machine-type-policy"}
EXPORT_ROUTES = {"data-export-download-url", "member-subject-export-detail", "member-subject-export-download"}


def _write(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


def _switch(world, *, modules=(), features=()):
    from apps.makerspaces.models import Makerspace
    space = Makerspace.objects.get(pk=world.space.pk)
    Makerspace.objects.filter(pk=space.pk).update(
        enabled_modules=sorted({*(space.enabled_modules or []), *modules}),
        enabled_features=sorted({*(space.enabled_features or []), *features}))


def join_request(operation, world):
    tag = JOIN_ROUTES.get(operation.bare_name)
    if tag is None:
        return {}
    from django.utils import timezone
    from apps.accounts.models import User
    from apps.makerspaces import membership_join_hold as hold
    from apps.makerspaces import membership_services
    from apps.makerspaces.membership_admission_settings import update_settings
    from apps.makerspaces.models import MakerspaceMembershipSettings, MembershipRequest
    username = f"d07a-applicant-{tag}-{world.space.pk}"
    with _write(world):
        _switch(world, modules=("membership",), features=("membership.hold_requests", "membership.ask_changes"))
        if not MakerspaceMembershipSettings.objects.filter(makerspace=world.space, configured=True).exists():
            update_settings(world.actor, type(world.space).objects.get(pk=world.space.pk), {"join_mode": "approval"})
        applicant = User.objects.filter(username=username).first() or User.objects.create_user(
            username=username, email=username + "@example.test", display_name=username,
            access_status=User.AccessStatus.ACTIVE)
        if applicant.email_verified_at is None:
            User.objects.filter(pk=applicant.pk).update(email_verified_at=timezone.now())
            applicant.refresh_from_db()
        row = MembershipRequest.objects.filter(makerspace=world.space, user=applicant).order_by("-pk").first()
        if row is None:
            membership_services.request_membership(applicant, type(world.space).objects.get(pk=world.space.pk))
            row = MembershipRequest.objects.filter(makerspace=world.space, user=applicant).order_by("-pk").first()
        if tag == "unhold" and row.state != MembershipRequest.State.HELD:
            row = hold.hold_request(world.actor, row, "D07 lane A hold")
    return {"pk": row.pk}


def minor_consent(operation, world):
    if operation.bare_name != "admin-minor-consent-record" or operation.method != "GET":
        return {}
    from apps.makerspaces import minors
    from apps.makerspaces.models_minors import GuardianConsent, GuardianConsentTerms, MinorProfile
    from tests.census.adapters.d07_models import local_row
    profile = local_row(MinorProfile, world)
    with _write(world):
        if not GuardianConsentTerms.objects.filter(makerspace=world.space, is_active=True).exists():
            minors.publish_terms(world.actor, world.space, "D07 lane A guardian terms", "d07a-1")
        if not GuardianConsent.objects.filter(profile=profile).exists():
            minors.sign_consent(world.actor, profile, "D07 Guardian", accepted=True,
                                method=GuardianConsent.Method.STAFF_RECORDED)
    return {}


def hours_bank(operation, world):
    if operation.bare_name not in BANK_ROUTES:
        return {}
    from apps.organizations.models import Organization, OrganizationMakerspace
    from tests.census.adapters.d07_models import local_row
    organization = local_row(Organization, world)
    with _write(world):
        _switch(world, modules=("bookings",), features=("bookings.organization_bookings",))
        OrganizationMakerspace.objects.get_or_create(
            organization=organization, makerspace=world.space,
            defaults={"relationship": OrganizationMakerspace.Relationship.AFFILIATE})
        # An allowance row: the bank GET has a witness (`banks` / `configured`) and the manual grant has a balance to add to.
        from apps.bookings.organization_hours_admin import update_allowance
        from apps.bookings.models_organization_hours import OrganizationHoursAllowance
        if not OrganizationHoursAllowance.objects.filter(makerspace=world.space, organization=organization).exists():
            update_allowance(type(world.space).objects.get(pk=world.space.pk), organization, world.actor,
                             allowance_minutes=600, period=OrganizationHoursAllowance.Period.NONE)
    return {}


def webhook_destination(operation, world):
    if operation.bare_name != "admin-notification-destination-rotate-secret":
        return {}
    from apps.admin_api.serializers_notification_destinations import save_destination
    from apps.integrations.models_destinations import NotificationDestination
    from apps.integrations.notification_enums import ChatNotificationChannel
    from apps.integrations.webhook_secrets import rotate_signing_secret
    label = "D07 lane A signed webhook"
    with _write(world):
        row = NotificationDestination.objects.filter(makerspace=world.space, label=label).first()
        if row is None:
            row = NotificationDestination(makerspace=world.space, channel=ChatNotificationChannel.WEBHOOK, label=label,
                                          payload_version=1)
            row.set_webhook_url("https://hooks.example.test/d07a")
            rotate_signing_secret(row)
            save_destination(row)
    return {"destination_id": row.pk}


def policy_row(operation, world):
    if operation.bare_name not in POLICY_ROUTES or operation.method != "GET":  # the PUT writes the row itself
        return {}
    from apps.machines.models import MachineType
    from apps.machines.policy_settings import update_policy
    from tests.census.adapters.d07_models import local_row
    machine_type = local_row(MachineType, world)
    with _write(world):
        update_policy(world.actor, type(world.space).objects.get(pk=world.space.pk), machine_type,
                      {"cert_reminder_days": 30, "reminder_lead_days": 14, "grace_days": 7})
    return {}


def export_job(operation, world):
    """The census export job in the state its route needs: AVAILABLE for a download link; a member's OWN personal (SUBJECT) job for the
    `member-subject-export-*` routes (the member needs an active membership, the `member_accounts` module and `membership.self_export`)."""
    name = operation.bare_name
    if name not in EXPORT_ROUTES:
        return {}
    from datetime import timedelta
    from django.utils import timezone
    from apps.data_export.models import DataExportJob
    from tests.census.adapters.d07_models import local_row
    job = local_row(DataExportJob, world)
    changes = {"status": DataExportJob.Status.AVAILABLE, "expires_at": timezone.now() + timedelta(days=1)}
    if name.startswith("member-subject-export"):
        from apps.makerspaces.models import MakerspaceMembership, MakerspaceRole
        _switch(world, modules=("member_accounts",), features=("membership.self_export",))
        with _write(world):
            if not MakerspaceMembership.objects.filter(user=world.actor, makerspace=world.space).exists():
                role = MakerspaceRole.objects.get(makerspace=world.space, slug="member")
                MakerspaceMembership.objects.create(user=world.actor, makerspace=world.space, assigned_role=role,
                                                    role=role.legacy_role or "custom", status="active")
        changes.update(fidelity="SUBJECT", requested_by=world.actor)
    with _write(world):
        DataExportJob.objects.filter(pk=job.pk).update(**changes)
    return {}


def own_member_card(operation, world):
    """`/member/cards/<kind>/<card_id>/...`: the CALLER's own live member card (`holder_access.own_card`), issued by `issue_card` to the
    census actor's member-track row (the same person is staff in this world)."""
    if "/member/cards/<str:kind>/" not in operation.path:
        return {}
    from apps.makerspaces.member_card_services import issue_card
    from apps.makerspaces.models import MakerspaceMembership, MemberCard
    from tests.census.inv_lane_a_01_D07 import _ensure_member
    _ensure_member(world)
    with _write(world):
        membership = MakerspaceMembership.objects.filter(user=world.actor, makerspace=world.space, assigned_role__slug="member").first()
        card = MemberCard.objects.filter(membership=membership, revoked_at__isnull=True).first() or issue_card(world.actor, membership)
    return {"kind": "member_card", "card_id": card.pk}


def facts(operation, world):
    if operation.bare_name == "admin-org-hours-bank-ledger" and operation.method == "POST":
        return {"entry": "grant", "minutes": 60, "reason": "D07 lane A grant"}
    if operation.bare_name == "admin-notification-destination-detail" and operation.method == "PUT":
        return {"channel": "telegram", "label": "D07 lane A desk", "telegram_chat_id": "100200300", "webhook_url": ""}
    if operation.bare_name == "admin-membership-request-hold":
        return {"note": "D07 lane A hold"}
    if operation.bare_name == "admin-membership-request-changes":
        return {"reason": "D07 lane A changes"}
    if operation.bare_name == "admin-machine-type-policy" and operation.method == "PUT":
        return {"cert_reminder_days": 31, "reminder_lead_days": 14, "grace_days": 7}
    return {}


BUILDERS = [join_request, minor_consent, hours_bank, webhook_destination, policy_row, export_job, own_member_card]
FACTS = [facts]

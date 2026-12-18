"""Lane C inventory shard, part 3 (C2): state of tax receipts, organizations, hosting invitations, staff, sponsors and member money.

Importing never touches the database; every row is get-or-create keyed by a marker and written by the production writer
(`DonationSettingsSerializer`, `create_gift`, `mark_gift`, `create_pledge`, `issue` (staff invitation), `invitation_row`,
`update_sender`, `link_event_sponsor`, `raise_charge`). The two ORM inserts are the ones the census already accepts for the same
tables (`Organization` + `OrganizationMembership` as `test_org_matrix_census_D07.org_world`, `EventSponsor` as `d02_family_a2`).
"""
from decimal import Decimal

MARK = "d07-lane-c3"
HOSTING_ROUTES = frozenset({"admin-makerspace-hosting-invitation-cancel", "admin-organization-hosting-invitation-cancel",
                            "admin-organization-hosting-invitations"})
ORG_ROUTES = HOSTING_ROUTES | {"admin-organization-email-sender", "organization-analytics"}
TAX_ROUTES = frozenset({"admin-donation-tax-receipt", "member-donation-tax-receipt"})
STAFF_ROUTES = frozenset({"admin-staff-roles-mfa-reset", "admin-staff-grouping-scope"})
INVITATION_ROUTES = frozenset({"admin-staff-invitation-resend", "admin-staff-invitation-revoke"})
MEMBER_MONEY = frozenset({"member-donations", "member-pledges", "member-pledge"})


def environment(operation, settings, monkeypatch):
    """Switches that are not role verdicts (the same ones `tests/hosting_requests/conftest.py` sets)."""
    from tests.census.inv_lane_c_06_D07 import environment as merge_environment
    merge_environment(operation, settings, monkeypatch)
    from tests.census.inv_lane_c_11_D07 import environment as late_environment
    late_environment(operation, settings, monkeypatch)
    if operation.bare_name in HOSTING_ROUTES:
        from tests.census.adapters.d07_org_builders_r14c import enable_hosting
        enable_hosting(settings, monkeypatch)
    if operation.bare_name == LOGO_ROUTE:  # the public-image storage double: the object exists and is a valid image
        from types import SimpleNamespace
        from apps.inventory import public_image_storage as images
        monkeypatch.setattr(images, "presigned_upload", lambda key, content_type, **options: {"url": "https://storage.example.test/" + key, "fields": {}})
        monkeypatch.setattr(images, "finalize_upload", lambda key: SimpleNamespace(status="ok", size=123))
        monkeypatch.setattr(images, "sniff_is_valid_image", lambda key: True)
    if operation.bare_name == "push-device-detail":  # throw-away keys for the push token fingerprint and the sealed token
        settings.PUSH_TOKEN_HMAC_KEY = "d07-lane-c-test-push-hmac-key-" + "x" * 16
    if operation.bare_name in {"loan-accountability-charge"}:  # the storage double: the return photo's object exists (EvidenceValidationResult)
        from apps.evidence.storage import EvidenceValidationResult
        monkeypatch.setattr("apps.evidence.storage.finalize_upload",
                            lambda evidence, max_bytes: EvidenceValidationResult(size=123, content_type="image/png"))


LOGO_ROUTE = "admin-sponsor-logo"


def _admitted(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


def _donor(world, email):
    from apps.payments.donations.identity import Donor
    return Donor(account=world.actor, name="D07 lane C donor", email=email, actor=world.actor)


def configure_nonprofit(world):
    """The non-profit profile with a LIVE India 80G exemption, written by the settings serializer the Space Manager's PUT uses."""
    from datetime import timedelta
    from django.utils import timezone
    from apps.payments.donations.models_donations import DonationSettings
    from apps.payments.donations.serializers_staff import DonationSettingsSerializer
    row = DonationSettings.for_makerspace(world.space)
    if row.pk and row.is_nonprofit and row.tax_exemptions:
        return
    today = timezone.localdate()
    payload = DonationSettingsSerializer(row, partial=True, data={
        "is_nonprofit": True, "legal_name": "D07 Trust", "signatory_name": "D07 Signatory", "signatory_title": "Treasurer",
        "tax_exempt_registrant_pan": "AAATS1234F",
        "tax_exemptions": [{"scheme": "in_80g", "number": "AAATS1234F20240", "valid_from": (today - timedelta(days=365)).isoformat(),
                            "valid_until": (today + timedelta(days=700)).isoformat()}]})
    payload.is_valid(raise_exception=True)
    with _admitted(world):
        payload.save(makerspace=world.space, updated_by=world.actor)


def tax_receipt(operation, world):
    """A RECEIVED gift of the actor carrying a frozen 80G receipt and an encrypted PAN (tenant key prepared by the committed world)."""
    if operation.bare_name not in TAX_ROUTES:
        return {}
    from tests.census.inv_lane_c_02_D07 import _settle
    from apps.payments.donations.models_donations import Donation
    from apps.payments.donations.services import create_gift
    from apps.payments.donations.settlement import mark_gift
    from apps.payments.models import Payment
    amount = Decimal("25.04")
    donation = Donation.objects.filter(makerspace=world.space, amount=amount).first()  # PII columns are not filterable: the amount is the marker
    if donation is None:
        configure_nonprofit(world)
        with _admitted(world):
            donation, _payment = create_gift(world.space, _donor(world, "d07-lane-c-tax@example.test"), amount=amount, note=MARK,
                                             source=Donation.Source.DESK, actor=world.actor, tax=(True, "ABCDE1234F", "1 Main St, Pune"))
    if donation.tax_receipt is None:
        _settle(world, Payment.objects.get(makerspace=world.space, subject_type="donation", subject_id=donation.pk))
        with _admitted(world):
            mark_gift(donation.pk, "paid_offline")
        donation.refresh_from_db()
    world.objects[donation._meta.label] = donation
    return {"pk": donation.pk}


def organization(world):
    """An approved Organization the home actor governs (profile and members) with the granted `view_audit` report action."""
    from apps.organizations.models import Organization, OrganizationMembership
    slug = f"d07c-org-{world.space.pk}"
    with _admitted(world):
        org = Organization.objects.filter(slug=slug).first() or Organization.objects.create(
            name=f"D07 lane C {world.space.pk}", slug=slug, review_status="approved")
        OrganizationMembership.objects.get_or_create(organization=org, user=world.actor, defaults={
            "governance_actions": ["manage_organization_members", "manage_organization_profile"], "granted_actions": ["view_audit"]})
    world.objects[org._meta.label] = org
    return org


def hosting_invitation(world, org):
    """A live INVITED hosting invitation of the organization (or of the space when `org` is None), by the production row writer."""
    from datetime import timedelta
    from django.utils import timezone
    from apps.hosting_requests import applicant, tokens
    from apps.hosting_requests.models import HostingRequest
    kind = HostingRequest.InviterKind
    email = f"d07-lane-c-{'org' if org else 'space'}@example.test"
    scope = {"inviter_organization": org} if org else {"inviter_makerspace": world.space}
    row = HostingRequest.objects.filter(source=HostingRequest.Source.INVITED, status=HostingRequest.Status.INVITED, **scope).first()
    if row is None:
        _raw, digest = tokens.mint()
        with _admitted(world):
            row = applicant.invitation_row(
                kind=kind.ORGANIZATION if org else kind.MAKERSPACE, makerspace=None if org else world.space, organization=org,
                actor=world.actor, invitee_email=email, space_name="", note="", invite_token_digest=digest,
                invite_expires_at=timezone.now() + timedelta(days=7))
            row.status = HostingRequest.Status.INVITED
            row.save()
    world.objects[row._meta.label] = row
    return row


def organization_routes(operation, world):
    name = operation.bare_name
    if name not in ORG_ROUTES:
        return {}
    if name == "admin-makerspace-hosting-invitation-cancel":
        return {"pk": hosting_invitation(world, None).pk}
    org = organization(world)
    if name == "organization-analytics":
        return {"organization_id": org.pk, "report_key": "taken-items"}
    if name == "admin-organization-email-sender":
        from apps.integrations.org_sender import update_sender
        with _admitted(world):
            update_sender(org, world.actor, sender_name="D07 lane C", reply_to="d07-lane-c@example.test")
        return {"pk": org.pk}
    invitation = hosting_invitation(world, org)
    return {"pk": org.pk, "invitation_id": invitation.pk}


def second_staff(world):
    """A second staff person (Inventory Manager) holding staff roles ONLY in this space (one account per space: the MFA-reset rule
    refuses a target with authority elsewhere): the maker of settlements and the target of the MFA-reset and grouping-scope routes."""
    from apps.accounts.models import User
    from apps.makerspaces.models import MakerspaceMembership
    from tests.fixed_roles.helpers import staff_account
    username = f"d07c-staff2-s{world.space.pk}"
    user = User.objects.filter(username=username).first()
    if user is None:
        with _admitted(world):
            user = staff_account(world.space, username, "inventory_manager")
    return MakerspaceMembership.staff_tracks.get(user=user, makerspace=world.space)


def pre_state(operation, world):
    """Rows the SHARED builders need before they run (called by the lane probes ahead of `prepare`)."""
    if operation.bare_name == "admin-staff-roles-mfa-reset":
        from apps.accounts.models import User
        from apps.makerspaces.models import MakerspaceMembership
        shared = User.objects.filter(username="d07c-mfa-target").first()  # `d07_subject_builders_r14c.mfa_target` keeps ONE account per name
        if shared is not None and not MakerspaceMembership.staff_tracks.filter(user=shared, makerspace=world.space).exists():
            User.objects.filter(pk=shared.pk).update(username=f"d07c-mfa-target-s{shared.pk}",  # rolled back with the case
                                                     email=f"d07c-mfa-target-s{shared.pk}@example.test")
    if operation.bare_name in STAFF_ROUTES:
        second_staff(world)


def staff_rows(operation, world):
    if operation.bare_name not in STAFF_ROUTES:
        return {}
    return {"membership_id": second_staff(world).pk}


def staff_invitation(operation, world):
    if operation.bare_name not in INVITATION_ROUTES:
        return {}
    from apps.accounts.models import StaffInvitation
    from apps.accounts.services_staff_invitations import issue
    row = StaffInvitation.objects.filter(makerspace=world.space, accepted_at__isnull=True, revoked_at__isnull=True).order_by("pk").first()
    if row is None:
        with _admitted(world):
            row, _raw = issue(world.actor, world.space.pk, email="d07-lane-c-staff@example.test", roles=["inventory_manager"])
    world.objects[row._meta.label] = row
    return {"invitation_id": row.pk}


def member_money(operation, world):
    """The actor's OWN received gift (list witness) and monthly pledge (list witness and the pledge action route)."""
    if operation.bare_name not in MEMBER_MONEY:
        return {}
    from apps.payments.donations.models_donations import Donation, DonationPledge
    from apps.payments.donations.pledges import create_pledge
    from apps.payments.donations.services import create_gift
    if operation.bare_name == "member-donations":
        from tests.census.inv_lane_c_02_D07 import _settle
        from apps.payments.models import Payment
        row = Donation.objects.filter(makerspace=world.space, donor=world.actor, amount=Decimal("25.06")).first()
        if row is None:
            with _admitted(world):
                row, payment = create_gift(world.space, _donor(world, "d07-lane-c-member@example.test"), amount=Decimal("25.06"),
                                           note=MARK, source=Donation.Source.DESK, actor=world.actor)
            _settle(world, payment)
        return {}
    pledge = DonationPledge.objects.filter(makerspace=world.space, donor=world.actor, amount=Decimal("12.34")).first()
    if pledge is None:
        with _admitted(world):
            pledge = create_pledge(world.space, _donor(world, "d07-lane-c-pledge@example.test"), amount=Decimal("12.34"), interval="monthly")
    world.objects[pledge._meta.label] = pledge
    return {"pk": pledge.pk} if operation.bare_name == "member-pledge" else {}


def event_sponsor(world):
    """The event-level sponsor row of the world's event, linked to the lane's sponsor through `link_event_sponsor`."""
    from apps.events.contributions.models_roles import EventSponsor
    from apps.payments.donations.sponsors import link_event_sponsor
    from tests.census.inv_lane_c_02_D07 import _sponsor
    event = world.objects["events.Event"]
    row = EventSponsor.objects.filter(event=event, makerspace=world.space, label=MARK).first()
    with _admitted(world):
        if row is None:
            row = EventSponsor.objects.create(event=event, makerspace=world.space, label=MARK)
        link_event_sponsor(_sponsor(world), row, actor=world.actor)
    return row


def sponsor_extras(operation, world):
    name = operation.bare_name
    if name == "admin-sponsor-charges":
        from apps.payments.donations.models_sponsors import SponsorshipCharge
        from apps.payments.donations.sponsors import raise_charge
        from tests.census.inv_lane_c_02_D07 import _sponsor
        sponsor = _sponsor(world)
        if not SponsorshipCharge.objects.filter(makerspace=world.space, sponsor=sponsor).exists():
            with _admitted(world):
                raise_charge(sponsor, actor=world.actor, amount=Decimal("40.00"), description=MARK)
    elif name == "admin-sponsor-event-links":
        event_sponsor(world)
    elif name == "public-event-sponsors":
        event_sponsor(world)
        return {"public_token": world.objects["events.Event"].public_token}
    elif name == "public-sponsor-wall":
        from tests.census.inv_lane_c_02_D07 import _sponsor
        _sponsor(world)
    return {}


def facts(operation, world):
    if operation.bare_name == "admin-platform-ip-rule" and operation.method in {"PATCH", "PUT", "POST"}:  # DELETE is bodyless
        return {"cidr": "203.0.113.0/24"}
    if operation.bare_name == LOGO_ROUTE and operation.method in {"POST", "PUT"}:
        return ({"content_type": "image/png", "filename": "d07-lane-c.png"} if operation.method == "POST"
                else {"object_key": f"sponsor/{world.space.pk}/d07lanec.png"})
    if operation.bare_name == "admin-sponsor-event-links" and operation.method == "POST":
        return {"event_sponsor": event_sponsor(world).pk}
    return {}


BUILDERS = (tax_receipt, organization_routes, staff_rows, staff_invitation, member_money, sponsor_extras)
FACTS = (facts,)

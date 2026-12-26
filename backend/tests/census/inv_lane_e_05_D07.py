"""D07 inventory lane E, part 5 (CEN-AE): builders for guardian consent, guest-pass waiver / sponsored guests, referrals and
verification. Real writers only; importing this module never touches the database.

* guardian sign / revoke: the census actor is the guardian of a minor profile (`local_row`), the consent text is published
  (`minors.publish_terms`); the revoke route also needs a standing consent (`minors.sign_consent`, guardian account).
* guest-pass waiver: a live pass HELD by the census actor and a published waiver (`waiver_services.publish_waiver`).
* sponsored-guest revoke: a live pass SPONSORED by the census actor.
* referrals: `Makerspace.referrals_enabled` on and `can_refer` granted by `membership_verification.set_can_refer`.
* verification: `can_verify` granted by `set_can_verify`; the body names the community membership row.
"""
MINORS = {"member-guardian-consent-sign": False, "member-guardian-consent-revoke": True}
PASS_ROUTES = {"member-guest-pass-waiver": "holder", "member-sponsored-guest-revoke": "sponsor", "member-sponsored-guests": "sponsor"}
DELEGATION = {"member-referrals": "set_can_refer", "member-verification": "set_can_verify"}


def _short(operation):
    return operation.name.split(":")[-1]


def _write(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


def _switch(world, *, modules=(), features=(), **fields):
    from apps.makerspaces.models import Makerspace
    space = Makerspace.objects.get(pk=world.space.pk)
    Makerspace.objects.filter(pk=space.pk).update(
        enabled_modules=sorted({*(space.enabled_modules or []), *modules}),
        enabled_features=sorted({*(space.enabled_features or []), *features}), **fields)


def guardian(operation, world):
    name = _short(operation)
    if name not in MINORS:
        return {}
    from apps.makerspaces import minors
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.models_minors import GuardianConsent, GuardianConsentTerms, MinorProfile
    from tests.census.adapters.d07_models import local_row
    _switch(world, modules=("membership",), features=("membership.minors",))
    profile = local_row(MinorProfile, world)
    with _write(world):
        MinorProfile.objects.filter(pk=profile.pk).update(guardian_user=world.actor, cleared_at=None)
        profile.refresh_from_db()
        space = Makerspace.objects.get(pk=world.space.pk)
        if not GuardianConsentTerms.objects.filter(makerspace=space, is_active=True).exists():
            minors.publish_terms(world.actor, space, "D07 lane E guardian terms", "d07e-1")
        if MINORS[name] and not GuardianConsent.objects.filter(profile=profile, revoked_at__isnull=True).exists():
            minors.sign_consent(world.actor, profile, "D07 Guardian", accepted=True, method=GuardianConsent.Method.GUARDIAN_ACCOUNT)
    return {"profile_id": profile.pk}


def guest_pass(operation, world):
    side = PASS_ROUTES.get(_short(operation))
    if side is None:
        return {}
    from apps.makerspaces import waiver_services
    from apps.makerspaces.models import GuestPass, MakerspaceWaiver
    from tests.census.adapters.d07_models import local_row
    _switch(world, modules=("membership",), features=("membership.guest_passes",))
    if _short(operation) == "member-sponsored-guests" and operation.method == "POST":  # a new sponsorship: tenure wait off, an account to sponsor
        from apps.accounts.models import User
        from apps.makerspaces.guest_pass_policy import update_policy
        with _write(world):
            update_policy(world.actor, type(world.space).objects.get(pk=world.space.pk), {"sponsor_min_tenure_days": 0})
            if not User.objects.filter(username="d07e-sponsored-guest").exists():
                User.objects.create_user(username="d07e-sponsored-guest", email="d07e-sponsored-guest@example.test",
                                         display_name="d07e guest", access_status=User.AccessStatus.ACTIVE, account_kind="member")
        return {}
    row = local_row(GuestPass, world)
    # A sponsor sees and withdraws only a guest who took part (decision 2278): that pass is ACTIVE, the holder's is new.
    state = GuestPass.Status.ACTIVE if side == "sponsor" else GuestPass.Status.ISSUED
    with _write(world):
        GuestPass.objects.filter(pk=row.pk).update(**{side: world.actor, "status": state})
        if side == "holder" and not MakerspaceWaiver.objects.filter(makerspace=world.space, is_active=True).exists():
            waiver_services.publish_waiver(world.actor, world.space, "D07 lane E waiver", "d07e-1")
    return {"pass_id": row.pk}


def delegation(operation, world):
    writer = DELEGATION.get(_short(operation))
    if writer is None:
        return {}
    from apps.makerspaces import membership_verification
    from apps.makerspaces.models import MakerspaceMembership
    _switch(world, modules=("membership",), referrals_enabled=True)
    membership = world.objects.get("makerspaces.MakerspaceMembership:community") or MakerspaceMembership.objects.get(
        makerspace=world.space, user=world.actor)
    with _write(world):
        getattr(membership_verification, writer)(world.actor, membership, True)
    return {}


def facts(operation, world):
    name = _short(operation)
    if name == "member-organization-leave" and operation.method == "POST":  # facts run before builders: seat the member first
        from uuid import uuid4
        from apps.organizations.member_leave import membership_version
        from apps.organizations.models import OrganizationMembership
        from tests.census.inv_lane_e_01_D07 import organization
        pk = organization(operation, world)["pk"]
        seat = OrganizationMembership.objects.get(organization_id=pk, user=world.actor)
        return {"operation_id": str(uuid4()), "expected_version": membership_version(seat)}
    if name == "member-referrals":
        return {"invite_email": "d07e-referred@example.test"}
    if name == "member-verification":
        from apps.makerspaces.models import MakerspaceMembership
        from tests.census.inv_lane_a_01_D07 import _ensure_member  # facts run before builders: the member row must exist already
        _ensure_member(world)
        row = MakerspaceMembership.objects.filter(makerspace=world.space, user=world.actor).first()
        return {"membership_id": row.pk, "verified": True}
    if name == "member-guardian-consent-sign":
        return {"signed_name": "D07 Guardian", "accepted": True}
    if name == "member-sponsored-guests" and operation.method == "POST":
        return {"email": "d07e-sponsored-guest@example.test"}
    if name == "member-sponsored-guest-revoke":
        return {"reason": "D07 lane E revoke"}
    return {}


BUILDERS = [guardian, guest_pass, delegation]
FACTS = [facts]

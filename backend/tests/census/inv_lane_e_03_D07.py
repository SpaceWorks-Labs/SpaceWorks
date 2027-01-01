"""D07 inventory lane E, part 3 (CEN-AE): builders for the membership self-service families, made by the real writers.

* renewal status / photo presign and the member's own pause: an ACTIVE current term of the census member, in a space whose `membership`
  module and the `membership.self_service` / `membership.freeze` / `membership.freeze_self_service` features are on; the renewal plan
  re-asks the photo (`renewal_reask_photo`) so the presign is admitted.
* admission vouch: another person's open application (made by `request_membership`) in a VOUCH-mode space (`update_settings`), the
  census actor being an active community member with no tenure wait (`voucher_min_tenure_days` 0).
Importing this module never touches the database.
"""
RENEWAL_ROUTES = {"member-account-renewal", "member-account-renewal-photo"}
PAUSE_ROUTES = {"member-membership-pause"}
VOUCH_ROUTES = {"member-admission-vouch"}


def _short(operation):
    return operation.name.split(":")[-1]


def _write(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


def _switch(world, *, modules=(), features=()):
    from apps.makerspaces.models import Makerspace
    space = Makerspace.objects.get(pk=world.space.pk)
    Makerspace.objects.filter(pk=space.pk).update(
        enabled_modules=sorted({*(space.enabled_modules or []), *modules}),
        enabled_features=sorted({*(space.enabled_features or []), *features}))


def term_state(operation, world):
    name = _short(operation)
    if name not in RENEWAL_ROUTES | PAUSE_ROUTES:
        return {}
    from datetime import timedelta
    from django.utils import timezone
    from apps.makerspaces.models import MembershipPlan, MembershipTerm
    from tests.census.adapters.d07_models import local_row
    _switch(world, modules=("membership",), features=(
        "membership.self_service", "membership.freeze", "membership.freeze_self_service"))
    term = local_row(MembershipTerm, world)
    now = timezone.now()
    with _write(world):
        MembershipTerm.objects.filter(pk=term.pk).update(
            status=MembershipTerm.Status.ACTIVE, starts_at=now - timedelta(days=1), ends_at=now + timedelta(days=60),
            renewal_reasked_at=None)
        MembershipPlan.objects.filter(pk=term.plan_id).update(renewal_reask_photo=True)
    if name in PAUSE_ROUTES and operation.method == "DELETE":  # ending a pause needs a standing one, started by the member writer
        from apps.makerspaces import membership_freeze_services
        from apps.makerspaces.membership_freeze import active_freeze
        membership = term.membership
        if active_freeze(membership) is None:
            with _write(world):
                membership_freeze_services.start_freeze(world.actor, world.space.pk, membership.pk,
                                                        resume_on=(timezone.localdate() + timedelta(days=10)))
    return {}


def vouch_request(operation, world):
    if _short(operation) not in VOUCH_ROUTES:
        return {}
    from django.utils import timezone
    from apps.accounts.models import User
    from apps.makerspaces import membership_services
    from apps.makerspaces.membership_admission_settings import update_settings
    from apps.makerspaces.models import MakerspaceMembershipSettings, Makerspace, MembershipRequest
    username = f"d07e-vouch-applicant-{world.space.pk}"
    with _write(world):
        _switch(world, modules=("membership",), features=("membership.vouching",))
        space = Makerspace.objects.get(pk=world.space.pk)
        if not MakerspaceMembershipSettings.objects.filter(makerspace=space, configured=True).exists():
            update_settings(world.actor, space, {"join_mode": "vouch", "voucher_min_tenure_days": 0})
        applicant = User.objects.filter(username=username).first() or User.objects.create_user(
            username=username, email=username + "@example.test", display_name=username, access_status=User.AccessStatus.ACTIVE)
        if applicant.email_verified_at is None:
            User.objects.filter(pk=applicant.pk).update(email_verified_at=timezone.now())
            applicant.refresh_from_db()
        row = MembershipRequest.objects.filter(makerspace=space, user=applicant).order_by("-pk").first()
        if row is None:
            membership_services.request_membership(applicant, space)
            row = MembershipRequest.objects.filter(makerspace=space, user=applicant).order_by("-pk").first()
    return {"request_id": row.vouch_code}  # the path takes the applicant's code, never a row number


def facts(operation, world):
    if _short(operation) in VOUCH_ROUTES:
        return {"confirm": True}  # without it the route only names the applicant and records nothing
    if _short(operation) in PAUSE_ROUTES and operation.method == "POST":
        from datetime import timedelta
        from django.utils import timezone
        return {"resume_on": (timezone.localdate() + timedelta(days=10)).isoformat(), "reason": "D07 lane E pause"}
    if _short(operation) == "member-account-renewal-photo":
        return {"content_type": "image/png", "size": 1000}
    return {}


BUILDERS = [term_state, vouch_request]
FACTS = [facts]

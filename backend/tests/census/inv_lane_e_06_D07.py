"""D07 inventory lane E, part 6 (CEN-AE): builders for the invitation claim, the request resubmit and the member's own loan renewal.
Importing this module never touches the database.

* invitation claim: an open INVITE addressed to the census actor's verified email. `invite_membership` refuses a person who already
  holds an active membership (the census actor is staff), so the row is the exact shape that writer creates (kind invite, state
  invited, `invited_by`, member role).
* resubmit: the census actor's own application (`request_membership`, admission configured, `membership.ask_changes` on) that staff
  sent back with `membership_admission_changes.request_changes`.
* loan renewal: an ISSUED loan of the census actor with a due date, linked to its handout row (the shape `setup_loan` of the loan
  policy tests writes), the policy on AUTO and the `loans.renewals` feature on.
"""
CLAIM_ROUTES = {"membership-invitation-claim", "membership-invitation-claim-legacy"}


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


def _verified(world):
    from django.utils import timezone
    from apps.accounts.models import User
    if world.actor.email_verified_at is None:
        User.objects.filter(pk=world.actor.pk).update(email_verified_at=timezone.now())
        world.actor.refresh_from_db()


def invitation(operation, world):
    if _short(operation) not in CLAIM_ROUTES:
        return {}
    from apps.makerspaces.models import MakerspaceRole, MembershipRequest
    from apps.makerspaces.membership_helpers import normalized_email
    _verified(world)
    _switch(world, modules=("membership",))
    with _write(world):
        row = MembershipRequest.objects.filter(makerspace=world.space, invite_email=normalized_email(world.actor.email),
                                               kind=MembershipRequest.Kind.INVITE, state=MembershipRequest.State.INVITED).first()
        if row is None:
            row = MembershipRequest.objects.create(
                makerspace=world.space, user=None, invite_email=normalized_email(world.actor.email),
                kind=MembershipRequest.Kind.INVITE, state=MembershipRequest.State.INVITED, invited_by=world.actor,
                assigned_role=MakerspaceRole.objects.get(makerspace=world.space, slug="member"))
    return {"pk": row.pk}


def resubmit(operation, world):
    if _short(operation) != "membership-request-resubmit":
        return {}
    from apps.makerspaces import membership_services
    from apps.makerspaces.membership_admission_changes import request_changes
    from apps.makerspaces.membership_admission_settings import update_settings
    from apps.makerspaces.models import Makerspace, MakerspaceMembershipSettings, MembershipRequest
    _verified(world)
    _switch(world, modules=("membership",), features=("membership.ask_changes",))
    with _write(world):
        space = Makerspace.objects.get(pk=world.space.pk)
        if not MakerspaceMembershipSettings.objects.filter(makerspace=space, configured=True).exists():
            update_settings(world.actor, space, {"join_mode": "approval"})
        row = MembershipRequest.objects.filter(makerspace=space, user=world.actor).order_by("-pk").first()
        if row is None:
            membership_services.request_membership(world.actor, space)
            row = MembershipRequest.objects.filter(makerspace=space, user=world.actor).order_by("-pk").first()
        if row.state != MembershipRequest.State.CHANGES_REQUESTED:
            row = request_changes(world.actor, row, "D07 lane E changes")
    return {"pk": row.pk}


def loan(operation, world):
    if _short(operation) != "member-loan-renew":
        return {}
    from datetime import timedelta
    from django.utils import timezone
    from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem, PublicToolLoan
    from apps.inventory.models import InventoryProduct
    from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
    from tests.census.adapters.d07_models import local_row
    _switch(world, modules=("membership", "request_workflow"), features=("loans.renewals",))
    product = local_row(InventoryProduct, world)
    due = timezone.now() + timedelta(days=1)
    with _write(world):
        row = HardwareRequest.objects.filter(makerspace=world.space, requester=world.actor, status="issued").first()
        if row is None:
            row = HardwareRequest.objects.create(
                makerspace=world.space, requester=world.actor, requester_username=world.actor.username,
                requester_contact_email=world.actor.email, requester_contact_verified=True,
                status="issued", issued_at=timezone.now(), return_due_at=due)
            HardwareRequestItem.objects.create(request=row, product=product, requested_quantity=1, accepted_quantity=1,
                                               issued_quantity=1)
            PublicToolLoan.objects.create(makerspace=world.space, request=row, requester=world.actor, target_type="direct",
                                          target_id=row.pk, target_label=product.name, source="admin_direct", due_at=due)
        policy = MakerspaceLoanPolicy.for_makerspace(world.space)
        if policy.loan_renewal_mode != "auto":
            MakerspaceLoanPolicy.objects.update_or_create(makerspace=world.space, defaults={"loan_renewal_mode": "auto"})
    return {"pk": row.pk}


BUILDERS = [invitation, resubmit, loan]

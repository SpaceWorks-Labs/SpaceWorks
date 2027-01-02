"""Staff-created person records for people who will never hold an account.

This is the identity path an accounts-off deployment runs on, and it is deliberately
**not** gated by any module. A person record is core RBAC state, the same reasoning
that keeps the staff roster ungated (plan A7), while `accounts` now means self-service
enrolment rather than identity itself. This path stays available with `accounts` on
too: a space that runs member accounts still has walk-ins at the counter.

The record is a real `User` with an **unusable password** and no verified email, which
is what makes creating one an act of *naming a person*, not of provisioning a login.
Everything downstream then works untouched, because every requester relation in the
system is a non-null PROTECT FK to `User` on a PII-mapped model: direct handouts,
machine-service jobs submitted on a member's behalf, accountability and the
access-restriction flow all take this row exactly as they take a self-registered one.
"""

from django.utils.translation import gettext
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_makerspace
from apps.accounts import rbac, walk_in_contact
from apps.accounts.staff_identity import PERSON_KIND
from apps.accounts.models import User
from apps.accounts.username_allocation import allocate_username
from apps.audit import services as audit
from apps.makerspaces.membership_activation import _activate_membership
from apps.makerspaces.membership_services import _member_role, normalized_email


def create_walk_in_member(actor, makerspace, *, display_name, email="", phone="", application_answers=None,
                          existing_user_id=None, another_person=False):
    """Name a person, then complete admission or leave the application pending.

    A phone number this space already holds for a walk-in raises ``PossibleDuplicate``, so a returning visitor keeps
    one record. Staff then answer with ``existing_user_id``, or ``another_person`` when two people share a phone.
    """
    display_name = (display_name or "").strip()
    if not display_name:
        raise ValidationError({"display_name": gettext("A name is required.")})
    email = normalized_email(email)
    phone = (phone or "").strip()

    with transaction.atomic():
        # Makerspace first, matching the lock order every membership service uses. A
        # concurrent role edit and walk-in creation otherwise take the two rows in
        # opposite orders and deadlock.
        makerspace = lock_makerspace(makerspace.pk, role="write")
        from apps.makerspaces.member_unit_scope import require_space_wide
        from apps.makerspaces.membership_join_units import place_added_member, unit_for_added_member
        unit = unit_for_added_member(actor, makerspace, rbac.Action.ISSUE_DIRECT_LOAN)
        from apps.makerspaces.walk_in_matching import PossibleDuplicate, matching_walk_ins, use_existing
        if existing_user_id is not None:
            return use_existing(actor, makerspace, existing_user_id, phone)
        known = [] if another_person else matching_walk_ins(actor, makerspace, phone)
        if known:
            raise PossibleDuplicate(actor, makerspace, known)
        if walk_in_creates_guest_pass(makerspace):
            # A guest belongs to no unit, so staff limited to one could never find the pass again.
            require_space_wide(actor, makerspace.pk, rbac.Action.ISSUE_DIRECT_LOAN)
            return _create_walk_in_guest(actor, makerspace, display_name, email, phone)
        from apps.makerspaces.membership_admission_settings import ensure_join_allowed
        from apps.makerspaces.platform import module_enabled
        policy = ensure_join_allowed(makerspace)
        user = _new_user(display_name, email, phone)
        if policy.configured and module_enabled(makerspace, "membership"):
            from apps.makerspaces.membership_admission_direct import admit_walk_in
            membership = admit_walk_in(actor, makerspace, user, application_answers)
            from apps.makerspaces.models import MembershipRequest
            place_added_member(actor, membership, unit)
            if isinstance(membership, MembershipRequest):
                audit.record(actor, "member.walk_in_application_created", makerspace=makerspace,
                             target=membership, meta={"has_email": bool(email), "has_phone": bool(phone)})
                return membership
        else:
            membership = _activate_membership(
                actor, makerspace, user, _member_role(makerspace), source="walk_in"
            )
            place_added_member(actor, membership, unit)
        # Referral invitations auto-activate. A staff-created bearer identity must not
        # inherit that delegation from the model's historical default.
        if membership.can_refer:
            membership.can_refer = False
            membership.save(update_fields=["can_refer"])
        audit.record(
            actor,
            "member.walk_in_created",
            makerspace=makerspace,
            target=membership,
            meta={"has_email": bool(email), "has_phone": bool(phone)},
        )
        walk_in_contact.offer(actor, makerspace, user)
        return membership


def walk_in_creates_guest_pass(makerspace):
    """Decision 223 (i): with guest passes on and the space's setting `guest_pass` (the default), a
    walk-in gets a pass for today instead of a membership. `membership` keeps the legacy behaviour."""
    from apps.makerspaces.guest_pass_policy import guest_passes_on, policy_for
    return guest_passes_on(makerspace) and policy_for(makerspace).walk_in_registration_creates == "guest_pass"


def _create_walk_in_guest(actor, makerspace, display_name, email, phone):
    """Name the person and issue today's staff guest pass. Never creates a membership (gap G1)."""
    from apps.makerspaces.guest_pass_issue import issue_staff_pass
    user = _new_user(display_name, email, phone)
    guest_pass, _created = issue_staff_pass(actor, makerspace, user)
    audit.record(actor, "member.walk_in_guest_pass_created", makerspace=makerspace, target=guest_pass,
                 meta={"has_email": bool(email), "has_phone": bool(phone)})
    walk_in_contact.offer(actor, makerspace, user)
    return guest_pass


def _new_user(display_name, email, phone):
    """A fresh person record. This path NEVER binds to an existing account.

    Binding an account to a roster is the account owner's decision: they accept an
    invitation (decision 2255). The typed email is kept as an unconfirmed contact, whether
    or not an account has it: a front-desk form must not tell who has one, and the
    record never blocks the address for its owner (`account_q`).
    """

    def create(username):
        user = User(
            username=username,
            account_kind=PERSON_KIND,
            display_name=display_name[:200],
            email=email,
            # Free-text contact only. NEVER `phone_e164`: that column is a login
            # identity, and counter-entered contact has not been verified.
            phone=phone[:32],
            role=User.Role.REQUESTER,
            access_status=User.AccessStatus.ACTIVE,
            # This marker, not merely an unusable password, blocks recovery paths.
            is_walk_in=True,
        )
        user.set_unusable_password()
        user.save()
        return user

    return allocate_username(display_name, create=create)

"""The showcase makerspace itself, its staff, its members and one restricted account.

The space is created through the staff create serializer (owner organization and
the `makerspace.created` audit included), modules through `apply_profile`
and every capability through `setup_settings.save_space`, the audited settings path.
Staff are people granted roles through `grant_staff_role`; members join through invite
+ approval, the same membership services the console uses, which also raises their dues.
"""
from types import SimpleNamespace

from django.core.management.base import CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.authority_notice_signals import lock_access_user
from apps.accounts.staff_identity import context_label
from apps.accounts.models import User
from apps.accounts.principal_guards import refuse_anonymous_requester_access_mutation
from apps.admin_api.permissions import require_user_access_mutation
from apps.admin_api.serializers_makerspaces import MakerspaceSerializer
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.machines.models import MachineType
from apps.makerspaces.capabilities import FEATURES
from apps.makerspaces.capability_definitions import RETIRED_FEATURES
from apps.makerspaces.capability_validation import prune_features
from apps.makerspaces.membership_plan_services import create_term
from apps.makerspaces.membership_services import approve_request, claim_invitation, invite_membership
from apps.makerspaces.membership_term_charges import raise_term_start
from apps.makerspaces.module_install import apply_profile, install_module
from apps.makerspaces.module_profiles import EVERYTHING
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.setup_settings import save_space
from apps.makerspaces.public_profile_handles import claim_for_signup
from apps.makerspaces.staff_role_grants import grant_staff_role
from apps.organizations.models import Organization

from . import _showcase_data as data

# The two-person check (L5) would park every seeded desk receipt waiting for a second
# person; the showcase demonstrates settled dues, so it stays off. (Staff MFA is no longer
# a switch: showcase staff get the 3-day staff-MFA grace from their first sign-in.)
# Decision 319: retired features (machine certifications, reminders, induction events) can no longer be
# turned on, so the seed leaves them off rather than making the whole capability write refuse.
FEATURES_LEFT_OFF = frozenset({"billing.maker_checker"}) | RETIRED_FEATURES


def _owned_showcase_account(user, kind):
    return (
        context_label(user) == kind and user.retired_at is None
        and user.email == f"{user.username.replace('_', '.')}@example.org"
        and AuditLog.objects.filter(action="showcase.account_created", target_type="accounts.user",
                                    target_id=str(user.pk), actor_id=user.pk).exists()
    )


def check_showcase_usernames(accounts):
    for user in User.objects.filter(username__in=accounts):
        if not _owned_showcase_account(user, accounts[user.username]):
            raise CommandError(f"Existing account {user.username!r} is not owned by the showcase seed.")


@transaction.atomic
def member_account(username, display_name, password, kind="member", **flags):
    user = User.objects.select_for_update().filter(username=username).first()
    if user is None:
        user = User.objects.create_user(
            username, email=f"{username.replace('_', '.')}@example.org", password=password,
            account_kind=kind, display_name=display_name, phone="+44 7700 900123",
            email_verified_at=timezone.now(), **flags,
        )
        audit.record(user, "showcase.account_created", target=user)
        if kind == "member":
            claim_for_signup(user)
        return user
    if not _owned_showcase_account(user, kind):
        raise CommandError(f"Existing account {username!r} is not owned by the showcase seed.")
    from django.contrib.auth.hashers import check_password
    from apps.accounts.credential_revocation import revoke_sessions_only
    if not check_password(password, user.password):
        user.set_password(password)
        user.save(update_fields=["password"])
        revoke_sessions_only(user, reason="showcase.password_rotated", actor=user)
    if kind == "member" and not user.public_handle:
        claim_for_signup(user)
    return user


@transaction.atomic
def enable_features(space, keys, actor, *, module=None):
    if module and module not in space.enabled_modules:
        install_module(space, module, actor=actor)
    from apps.core.lock_order import lock_makerspace
    locked = lock_makerspace(space.pk, role="write", no_key=True)
    features, _ = prune_features(set(locked.enabled_features) | set(keys), locked.enabled_modules)
    save_space(actor, locked, {"enabled_features": features})
    space.refresh_from_db()


def create_space(root):
    organization = Organization.objects.filter(name=data.ORGANIZATION).first()
    owner = ({"organization_id": organization.pk} if organization
             else {"organization_name": data.ORGANIZATION})
    serializer = MakerspaceSerializer(data={
        "name": data.NAME, "slug": data.SLUG, "location": data.LOCATION,
        "public_inventory_enabled": True, **owner,
    }, context={"request": SimpleNamespace(user=root)})
    serializer.is_valid(raise_exception=True)
    with transaction.atomic():
        space = serializer.save(created_by=root)
        audit.record(root, "makerspace.created", makerspace=space, target=space)
    apply_profile(space, EVERYTHING, actor=root)
    space.refresh_from_db()
    # Every feature the installed module set can carry; a module this deployment does
    # not ship would otherwise make the whole capability write refuse.
    features, _unsupported = prune_features(
        [key for key in FEATURES if key not in FEATURES_LEFT_OFF], space.enabled_modules)
    with transaction.atomic():
        space = save_space(root, space, {
            "enabled_features": features,
            "public_site_enabled": True,
            "public_stats_enabled": True,
            "public_display_name": data.NAME,
            "membership_dues_amount": "25.00",
        })
    # L26 (#170): every stats section, a headline row and the lobby TV board.
    from apps.makerspaces.public_stats_settings import save_config
    save_config(root, space, {
        "sections": ["events", "machines", "printing", "lending", "community"],
        "headline": ["community.active_members", "events.attendees", "printing.hours", "lending.loans"],
        "tv_mode_enabled": True,
    })
    return space


def create_staff(space, root, password):
    builtin_types = list(MachineType.objects.filter(makerspace__isnull=True, is_builtin=True)
                         .values_list("pk", flat=True))
    staff = {}
    for username, name, role_slug in data.STAFF:
        # One account per person: a staff member is a person granted roles (#63).
        user = member_account(username, name, password)
        if not MakerspaceMembership.staff_tracks.filter(makerspace=space, user=user).exists():
            grant_staff_role(
                makerspace=space, user=user, actor=root, roles=[space.roles.get(slug=role_slug)],
                machine_type_ids=builtin_types if role_slug == "machine_manager" else [],
            )
        staff[role_slug] = user
    # Settings authority (#101): the demo Machine Manager runs machine settings themselves;
    # the Inventory Manager shows the read-only state with only rental timing editable.
    from apps.makerspaces.settings_authority_writes import set_grants
    set_grants(root, space, "machines", [staff["machine_manager"].pk])
    return SimpleNamespace(manager=staff["space_manager"], inventory=staff["inventory_manager"],
                           machines=staff["machine_manager"], desk=staff["handover"])


@transaction.atomic
def create_members(space, root, manager, plan, password):
    from apps.core.lock_order import lock_makerspace
    lock_makerspace(space.pk, role="write")
    role = space.roles.get(slug="member")
    members = {}
    for username, name in (*data.MEMBERS, data.RESTRICTED_MEMBER):
        user = restore(root, member_account(username, name, password))
        invite = invite_membership(manager, space, user.email, role)
        claimed = claim_invitation(user, invite.pk)
        if isinstance(claimed, MakerspaceMembership):
            if not claimed.terms.exists():
                raise_term_start(manager, create_term(manager, claimed, plan))
        else:
            approve_request(manager, claimed, role, plan=plan)
        members[username] = user
    return members


def restrict(root, user, reason):
    """Mirror of the superadmin restrict endpoint: its guards, write and audit entry."""
    with transaction.atomic():
        user = lock_access_user(user.pk, no_key=False)  # its spaces first, as the endpoint does
        require_user_access_mutation(root, user)
        refuse_anonymous_requester_access_mutation(user)
        user.access_status = User.AccessStatus.RESTRICTED
        user.restriction_reason = reason
        user.save(update_fields=["access_status", "restriction_reason"])
        audit.record(root, "user.access_restricted", target=user,
                     meta={"status": user.access_status, "reason": reason})
    return user


def restore(root, user):
    """Mirror of the superadmin restore endpoint, for a member left restricted by a
    previous showcase run (members are global accounts and survive the purge)."""
    with transaction.atomic():
        # no_key: no key column changes, and `create_members` already holds this row that way.
        user = lock_access_user(user.pk)
        if user.access_status == User.AccessStatus.ACTIVE:
            return user
        require_user_access_mutation(root, user)
        refuse_anonymous_requester_access_mutation(user)
        user.access_status = User.AccessStatus.ACTIVE
        user.restriction_reason = ""
        user.save(update_fields=["access_status", "restriction_reason"])
        audit.record(root, "user.access_restored", target=user)
    return user

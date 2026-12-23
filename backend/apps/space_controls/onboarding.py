"""Onboarding end to end: approve a hosting request, create the space, invite its
Space Manager (#185 item 5). No trial: plans were declined (#185) and the managed
limiter's optional trial is a separate, off-by-default switch (#187A).

Every state change still goes through ``hosting_requests.workflow`` (accept and the
makerspace link); the space itself is created exactly as the /control/ add form does it
(a ``Makerspace`` save, then ``assign_owner_organization``), so its signals seed the
default roles and its owner rules apply. All of it commits together.
"""

from django.utils.translation import gettext
from django.db import IntegrityError, transaction
from django.http import Http404
from django.utils.text import slugify
from rest_framework.exceptions import ValidationError

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.hosting_requests import notifications, workflow
from apps.hosting_requests.applicant import require_superadmin
from apps.hosting_requests.exceptions import HostingRequestConflict
from apps.hosting_requests.models import HostingRequest
from apps.hosting_requests.prefill import join_organization
from apps.makerspaces.models import Makerspace
from apps.makerspaces.space_kind import apply_kind_defaults

from .write_policy import control_context

S = HostingRequest.Status


def _owner(row, organization_id, new_organization_name):
    if organization_id and new_organization_name:
        raise ValidationError({"organization_id": gettext("Choose an existing organization or a new name, not both.")})
    if organization_id or new_organization_name:
        return organization_id, (new_organization_name or None)
    joined = join_organization(row)
    if joined is not None:
        return joined.pk, None
    if row.organization_choice == HostingRequest.OrganizationChoice.JOIN:
        raise ValidationError({"organization_id": gettext("The inviting organization is no longer active; choose an owner.")})
    return None, (row.new_organization_name or row.space_name)


def _check_approvable(row):
    if row.created_makerspace_id is not None:
        raise HostingRequestConflict(gettext("A space was already created from this request."))
    if row.status not in (S.SUBMITTED, S.ACCEPTED):
        raise HostingRequestConflict()


def _create_space(actor, row, name, slug, *, allocate_slug):
    if not allocate_slug:
        if not slug:
            raise ValidationError({"slug": gettext("Enter a web address name for the space.")})
        if Makerspace.objects.filter(slug=slug).exists():
            raise ValidationError({"slug": gettext("This web address name is already taken.")})
    base = slug[:44] or "space"
    for _ in range(5):
        if allocate_slug:
            slug, suffix = base, 2
            while Makerspace.objects.filter(slug__iexact=slug).exists():
                slug = f"{base}-{suffix}"
                suffix += 1
        try:
            with transaction.atomic():
                return Makerspace.objects.create(
                    name=name, slug=slug, location=row.location, kind=row.requested_kind, created_by=actor,
                )
        except IntegrityError as exc:
            constraint = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)
            if constraint != "makerspaces_makerspace_slug_key":
                raise
            if not allocate_slug:
                raise ValidationError({"slug": gettext("This web address name is already taken.")}) from exc
    raise HostingRequestConflict(gettext("That space address is being allocated. Try again."))


def _invite_organization(actor, row, organization, *, new_owner, from_control):
    joined = row.organization_choice == HostingRequest.OrganizationChoice.JOIN
    founder = new_owner and from_control and not joined
    if not (founder or (joined and row.inviter_organization_id == organization.pk)):
        return
    from apps.accounts import rbac
    from apps.organizations import governance
    from apps.organizations.services_invitations import create_invitation

    create_invitation(
        organization, actor=actor, invitee_email=row.applicant_email,
        governance_actions=sorted(governance.GOVERNANCE_ACTIONS) if founder else [],
        granted_actions=sorted(rbac.ORGANIZATION_GRANTABLE_ACTIONS) if founder else [],
    )


def approve(actor, request_id, *, name="", slug="", organization_id=None, new_organization_name="",
            invite_manager=True, kind="", from_control=False):
    """Returns ``(request, makerspace, invitation_status)``."""
    from apps.organizations.services_owner import assign_owner_organization

    require_superadmin(actor)
    invitation = None
    with transaction.atomic(), control_context():
        candidate = HostingRequest.objects.filter(pk=request_id).first()
        if candidate is None:
            raise HostingRequestConflict()
        _check_approvable(candidate)
        if from_control and not candidate.applicant_email:
            raise ValidationError({"detail": gettext("This request has no applicant address to invite.")})
        if kind and kind != candidate.requested_kind:
            raise ValidationError({"kind": gettext("The space kind must match what the applicant requested.")})
        name = str(name or candidate.space_name).strip()[:200]
        slug = slugify(str(slug or candidate.proposed_slug or name))[:50]
        owner_id, owner_name = _owner(candidate, organization_id, str(new_organization_name or "").strip())
        lock_makerspaces((candidate.inviter_makerspace_id,), role="write")
        space = _create_space(actor, candidate, name, slug, allocate_slug=from_control)
        audit.record(actor, "makerspace.created", makerspace=space, target=space,
                     meta={"via": "onboarding", "kind": space.kind, "hosting_request_id": candidate.pk})
        space = apply_kind_defaults(actor, space)
        # Owner assignment takes the organization lock before the hosting request is locked.
        owner = assign_owner_organization(actor, space.pk, organization_id=owner_id, new_name=owner_name)
        try:
            row = workflow._locked(pk=request_id, updated_at=candidate.updated_at,
                                   inviter_makerspace_id=candidate.inviter_makerspace_id,
                                   inviter_organization_id=candidate.inviter_organization_id)
        except Http404:
            raise HostingRequestConflict() from None
        _check_approvable(row)
        if row.status == S.SUBMITTED:
            workflow.accept(actor, row.pk, notify=not from_control)
        row = workflow.link_created_makerspace(actor, row.pk, space)
        invitation_requested = bool(invite_manager and row.applicant_email)
        if invitation_requested:
            invitation = _invite(actor, space, row.applicant_email)
            if invitation is None and from_control:
                # /control/ approval is all or nothing (line-platform-02-r2): no space without its manager's invitation.
                raise ValidationError({"detail": gettext(
                    "The Space Manager invitation could not be issued (Email could not be turned on for the "
                    "space). Nothing was created.")})
            _invite_organization(actor, row, owner.organization, new_owner=owner_id is None, from_control=from_control)
        audit.record(actor, "space_control.space_onboarded", makerspace=space, target=space, meta={
            "hosting_request_id": row.pk, "manager_invited": invitation is not None,
        })
        if from_control:
            if invitation is not None:
                from apps.accounts.staff_invitation_delivery import deliver
                transaction.on_commit(lambda: deliver(*invitation))
            notifications.schedule_created(row, space)
    status = "unavailable" if invitation_requested else "skipped"
    if invitation is not None and not from_control:
        from apps.accounts.staff_invitation_delivery import deliver
        status = deliver(*invitation).get("delivery_status") or "unavailable"
    return row, space, status


def _invite(actor, space, email):
    """A hosted space needs mail for its manager's invitation, so Email is turned on."""
    from apps.accounts.services_staff_invitations import issue, onboarding_available
    from apps.makerspaces.module_install import ModuleInstallError, install_module

    if "email" not in set(space.enabled_modules or []):
        try:
            install_module(space, "email", actor)
        except ModuleInstallError:
            return None
        space.refresh_from_db()
    if not onboarding_available(space):
        return None
    return issue(actor, space.pk, email=email, roles=["space_manager"])

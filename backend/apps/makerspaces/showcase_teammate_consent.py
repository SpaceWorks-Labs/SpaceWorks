"""Consent around being put on someone's project (SECURITY-REVIEW-JOIN F-4, decisions 981/987).

Owner decision 981 keeps teammates auto-added, so the safeguards sit around it instead of in front of it:

* the added person gets an in-app notice (`ProjectTeammate.seen_at` is null until they see it) and may leave;
* leaving or declining writes a `TeammateBlock`, so that owner can never add them again until they lift it;
* an owner can only add so many people per hour;
* a MINOR (an account a space recorded as under age) is never auto-added: they get a `ProjectInvite` that needs their
  own acceptance, and acceptance additionally needs the guardian consent the minors rules already require.
"""
from datetime import timedelta

from django.db import transaction
from django.http import Http404
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import Throttled, ValidationError

from apps.audit import services as audit
from apps.audit.models import AuditLog

from .models_account_profile import AccountProject
from .models_showcase import MAX_TEAMMATES, ProjectInvite, ProjectTeammate, TeammateBlock

ADDS_PER_HOUR = 20


def refuse_add(owner, person):
    """One answer for every refusal, so a block is not an oracle for who blocked whom."""
    if TeammateBlock.objects.filter(owner=owner, person=person).exists():
        raise ValidationError({"account_id": gettext("That person cannot be added.")})


def enforce_rate_limit(owner):
    since = timezone.now() - timedelta(hours=1)
    recent = AuditLog.objects.filter(
        actor=owner, created_at__gte=since,
        action__in=("member.project_teammate_added", "member.project_invite_sent"),
    ).count()
    if recent >= ADDS_PER_HOUR:
        raise Throttled(detail=gettext("You are adding people too quickly; try again later."))


def is_minor(person):
    from .account_profile_minors import is_minor_account
    return is_minor_account(person)


def invite_minor(owner, project, person):
    """A minor becomes a pending invitation, never a teammate."""
    _row, created = ProjectInvite.objects.get_or_create(project=project, user=person, defaults={"invited_by": owner})
    if created:
        audit.record(owner, "member.project_invite_sent", target=person, meta={"project_id": project.pk})


def owner_invites(owner, project_id):
    owned = AccountProject.objects.filter(pk=project_id, profile__user=owner)
    if not owned.exists():
        raise Http404
    return ProjectInvite.objects.filter(project__in=owned)


def pending_invites(owner, project_id):
    from .account_profile import public_display_name_for_user

    return [
        {"id": row.pk, "account_id": row.user_id,
         "display_name": public_display_name_for_user(row.user, None), "created_at": row.created_at}
        for row in owner_invites(owner, project_id).select_related("user")
    ]


@transaction.atomic
def cancel_invite(owner, project_id, invite_id):
    row = owner_invites(owner, project_id).select_for_update().filter(pk=invite_id).first()
    if row is None:
        raise Http404
    row.delete()
    audit.record(owner, "member.project_invite_cancelled", target=owner, meta={"project_id": project_id})


def block_owner(owner_id, person):
    TeammateBlock.objects.get_or_create(owner_id=owner_id, person=person)


@transaction.atomic
def accept_invite(user, project_id):
    invites = ProjectInvite.objects.filter(project_id=project_id, user=user)
    if not invites.exists():
        raise Http404
    project = AccountProject.objects.select_for_update().filter(pk=project_id).first()
    if project is None:
        raise Http404
    invite = invites.select_for_update().first()
    if invite is None:
        raise Http404
    if is_minor(user):
        from .account_profile_minors import guardian_consented
        if not guardian_consented(user):
            raise ValidationError({"detail": gettext("A guardian's consent is needed first."),
                                   "code": "guardian_consent_required"})
    if project.teammates.count() >= MAX_TEAMMATES and not project.teammates.filter(user=user).exists():
        raise ValidationError({"account_id": gettext("At most 20 teammates are allowed.")})
    ProjectTeammate.objects.get_or_create(project=project, user=user,
                                          defaults={"added_by": invite.invited_by, "seen_at": timezone.now()})
    invite.delete()
    audit.record(user, "member.project_invite_accepted", target=user, meta={"project_id": project_id})


@transaction.atomic
def decline_invite(user, project_id):
    invite = ProjectInvite.objects.select_for_update(of=("self",)).select_related("project__profile").filter(
        project_id=project_id, user=user).first()
    if invite is None:
        raise Http404
    block_owner(invite.project.profile.user_id, user)
    invite.delete()
    audit.record(user, "member.project_invite_declined", target=user, meta={"project_id": project_id})


def _name(user):
    from .account_profile import display_name_for_user
    return display_name_for_user(user) if user is not None else ""


def notices(user):
    """What the person has not yet been told: pending invitations, projects they were added to, their blocks.

    Each row carries the other person's display name (never a handle or contact detail) so the screen can say who did it."""
    return {
        "invites": [{"project_id": row.project_id, "title": row.project.title, "invited_by": row.invited_by_id,
                     "invited_by_name": _name(row.invited_by), "created_at": row.created_at}
                    for row in ProjectInvite.objects.filter(user=user).select_related("project", "invited_by")],
        "added": [{"project_id": row.project_id, "title": row.project.title, "added_by": row.added_by_id,
                   "added_by_name": _name(row.added_by), "added_at": row.added_at}
                  for row in ProjectTeammate.objects.filter(user=user, seen_at__isnull=True)
                  .select_related("project", "added_by")],
        "blocks": [{"owner_id": row.owner_id, "owner_name": _name(row.owner), "created_at": row.created_at}
                   for row in TeammateBlock.objects.filter(person=user).select_related("owner")],
    }


def mark_seen(user):
    ProjectTeammate.objects.filter(user=user, seen_at__isnull=True).update(seen_at=timezone.now())


def lift_block(user, owner_id):
    deleted, _ = TeammateBlock.objects.filter(person=user, owner_id=owner_id).delete()
    if not deleted:
        raise Http404
    audit.record(user, "member.project_block_lifted", target=user, meta={"owner_id": owner_id})

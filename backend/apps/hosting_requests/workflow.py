"""Hosting-request transitions. Lock order: space, organization, membership, request."""

from django.utils.translation import gettext
from datetime import timedelta

from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit import services as audit
from apps.core.lock_order import lock_audited_rows, lock_makerspaces
from apps.hosting_requests import authority, notifications, tokens
from apps.hosting_requests.applicant import (
    apply_applicant_fields, clean_reason, invitation_row, require_superadmin,
)
from apps.hosting_requests.exceptions import HostingLinkExpired, HostingRequestConflict
from apps.hosting_requests.models import HostingRequest, HostingRequestRevision
from apps.hosting_requests.open_cap import find_open_invitation, lock_invitation_scope
from apps.hosting_requests.verification import refuse_quick_repeat, rotate_access_token

S = HostingRequest.Status
INVITE_TTL = timedelta(days=14)
ALLOWED = frozenset({
    (S.INVITED, S.PENDING_VERIFICATION),
    (S.PENDING_VERIFICATION, S.PENDING_VERIFICATION),
    (S.PENDING_VERIFICATION, S.SUBMITTED),
    (S.INVITED, S.WITHDRAWN),
    (S.PENDING_VERIFICATION, S.WITHDRAWN),
    (S.SUBMITTED, S.ACCEPTED),
    (S.SUBMITTED, S.REJECTED),
    (S.ACCEPTED, S.REJECTED),
    (S.SUBMITTED, S.CHANGES_REQUESTED),
    (S.CHANGES_REQUESTED, S.SUBMITTED),
    (S.CHANGES_REQUESTED, S.REJECTED),
})
RESUBMIT_FIELDS = ("space_name", "location", "space_website_url", "description", "proposed_slug",
                   "new_organization_name")
from apps.hosting_requests.open_cap import (  # noqa: E402,F401 -- re-exported: the cap lives in open_cap.py
    MAX_OPEN_PER_PERSON, OPEN_STATUSES, cap_key, create_public_capped, under_open_cap)
def _transition(row, to):
    if (row.status, to) not in ALLOWED:
        raise HostingRequestConflict()
    row.status = to


def _locked(**lookup):
    row = lock_audited_rows(HostingRequest.objects.filter(**lookup), role="write", tenant_field="inviter_makerspace_id").first()
    if row is None:
        raise Http404()
    return row


@transaction.atomic
def create_public(data):
    now = timezone.now()
    row = HostingRequest(status=S.PENDING_VERIFICATION, source=HostingRequest.Source.PUBLIC)
    apply_applicant_fields(row, data)
    raw = rotate_access_token(row, now)
    row.save()
    notifications.schedule_verify(row, raw)
    return row, raw


def create_invitation(actor, *, makerspace_id=None, organization_id=None, invitee_email,
                      space_name="", note=""):
    if (makerspace_id is None) == (organization_id is None):
        raise ValidationError({"detail": gettext("Name exactly one inviting makerspace or organization.")})
    with transaction.atomic():
        lock_invitation_scope(actor, makerspace_id, organization_id)
        if makerspace_id is not None:
            makerspace = authority.resolve_makerspace_inviter(actor, makerspace_id)
            lock_makerspaces((makerspace_id,), role="write")
            organization = authority.offerable_owner_organization(actor, makerspace)
            kind, inviter_name = HostingRequest.InviterKind.MAKERSPACE, makerspace.name
        else:
            makerspace = None
            organization = authority.resolve_organization_inviter(actor, organization_id)
            kind, inviter_name = HostingRequest.InviterKind.ORGANIZATION, organization.name
        previous = find_open_invitation(actor, kind, makerspace_id, organization_id, invitee_email)
        if previous is not None:
            return previous, "", "already_created"
        raw, digest = tokens.mint()
        row = invitation_row(
            kind=kind, makerspace=makerspace, organization=organization, actor=actor,
            invitee_email=invitee_email, space_name=space_name, note=note,
            invite_token_digest=digest, invite_expires_at=timezone.now() + INVITE_TTL,
        )
        row.status = S.INVITED
        row.save()
        audit.record(
            actor, "hosting_request.invitation_created", makerspace=makerspace, target=row,
            meta={
                "inviter_makerspace_id": row.inviter_makerspace_id,
                "inviter_organization_id": row.inviter_organization_id,
            },
        )
    url, status = notifications.send_invitation(row, raw, inviter_name)
    return row, url, status


@transaction.atomic
def cancel_invitation(actor, *, pk, makerspace_id=None, organization_id=None):
    if (makerspace_id is None) == (organization_id is None):
        raise ValidationError({"detail": gettext("Name exactly one inviting makerspace or organization.")})
    kind = (HostingRequest.InviterKind.MAKERSPACE if makerspace_id is not None
            else HostingRequest.InviterKind.ORGANIZATION)
    scope = ({"inviter_makerspace_id": makerspace_id} if makerspace_id is not None
             else {"inviter_organization_id": organization_id})
    if makerspace_id is not None:
        authority.resolve_makerspace_inviter(actor, makerspace_id)
    else:
        authority.resolve_organization_inviter(actor, organization_id)
    if not HostingRequest.objects.filter(pk=pk, inviter_kind=kind, **scope).exists():
        raise Http404()
    row = _locked(pk=pk)
    if row.inviter_kind != kind or any(getattr(row, k) != v for k, v in scope.items()):
        raise HostingRequestConflict(gettext("This invitation changed. Refresh and try again."))
    _transition(row, S.WITHDRAWN)
    row.withdrawn_at = timezone.now()
    row.save(update_fields=["status", "withdrawn_at", "updated_at"])
    audit.record(
        actor, "hosting_request.invitation_cancelled",
        makerspace=row.inviter_makerspace, target=row, meta={},
    )
    return row


def _live_invitation(raw_invite_token, *, lock):
    digest = tokens.digest(raw_invite_token)
    rows = HostingRequest.objects.filter(
        invite_token_digest=digest, source=HostingRequest.Source.INVITED,
        status__in=(S.INVITED, S.PENDING_VERIFICATION), invite_expires_at__gt=timezone.now(),
    )
    row = (lock_audited_rows(rows, role="write", tenant_field="inviter_makerspace_id") if lock else rows).first()
    if row is None:
        raise Http404()
    return row


def resolve_invitation(raw_invite_token):
    return _live_invitation(raw_invite_token, lock=False)

def join_available(row):
    organization = row.inviter_organization
    return bool(organization is not None and organization.is_active)


@transaction.atomic
def submit_invited(raw_invite_token, data):
    row = _live_invitation(raw_invite_token, lock=True)
    choice = data.get("organization_choice") or HostingRequest.OrganizationChoice.OWN
    if choice == HostingRequest.OrganizationChoice.JOIN and not join_available(row):
        raise ValidationError({"organization_choice": gettext("Joining the inviting organization is not offered.")})
    apply_applicant_fields(row, data)
    row.organization_choice = choice
    if choice == HostingRequest.OrganizationChoice.JOIN:
        row.new_organization_name = ""
    _transition(row, S.PENDING_VERIFICATION)
    raw = rotate_access_token(row, timezone.now())
    row.save()
    audit.record(
        None, "hosting_request.invitation_answered",
        makerspace=row.inviter_makerspace, target=row, meta={},
    )
    notifications.schedule_verify(row, raw)
    return row


@transaction.atomic
def open_by_token(raw_access_token):
    row = _locked(access_token_digest=tokens.digest(raw_access_token))
    now = timezone.now()
    if row.status != S.PENDING_VERIFICATION:
        return row
    if row.verification_expires_at is None or row.verification_expires_at <= now:
        raise Http404()
    _transition(row, S.SUBMITTED)
    row.verified_at = now
    row.save(update_fields=["status", "verified_at", "updated_at"])
    audit.record(
        None, "hosting_request.submitted", makerspace=row.inviter_makerspace, target=row,
        meta={"source": row.source},
    )
    notifications.schedule_new(row)
    return row


@transaction.atomic
def accept(actor, row_id, notify=True):
    require_superadmin(actor)
    row = _locked(pk=row_id)
    _transition(row, S.ACCEPTED)
    row.decided_at, row.decided_by = timezone.now(), actor
    row.save(update_fields=["status", "decided_at", "decided_by", "updated_at"])
    audit.record(actor, "hosting_request.accepted", target=row, meta={})
    if notify:
        notifications.schedule_accepted(row)
    return row


@transaction.atomic
def reject(actor, row_id, reason):
    require_superadmin(actor)
    reason = clean_reason(reason)
    row = _locked(pk=row_id)
    if row.created_makerspace_id is not None:
        raise HostingRequestConflict(gettext("A makerspace was already created from this request."))
    _transition(row, S.REJECTED)
    row.decided_at, row.decided_by, row.rejection_reason = timezone.now(), actor, reason
    row.save(update_fields=["status", "decided_at", "decided_by", "rejection_reason", "updated_at"])
    audit.record(actor, "hosting_request.rejected", target=row, meta={})
    notifications.schedule_rejected(row)
    return row


def link_created_makerspace(actor, request_id, makerspace):
    """Record which makerspace a superadmin created from an accepted request.

    Runs inside the /control/ add view's transaction, after owner assignment locked
    makerspace -> organization. A refusal raises and rolls the whole creation back.
    The chosen owner is deliberately not compared with the applicant's choice.
    """
    require_superadmin(actor)
    rows = HostingRequest.objects.filter(pk=request_id, status=S.ACCEPTED, created_makerspace_id__isnull=True)
    inviter_id = rows.values_list("inviter_makerspace_id", flat=True).first()
    lock_makerspaces((makerspace.pk, inviter_id), role="write")
    row = rows.select_for_update().filter(inviter_makerspace_id=inviter_id).first()
    if row is None or row.status != S.ACCEPTED or row.created_makerspace_id is not None:
        raise HostingRequestConflict(gettext("Only an accepted request with no makerspace can be linked."))
    row.created_makerspace = makerspace
    row.save(update_fields=["created_makerspace", "updated_at"])
    audit.record(
        actor, "hosting_request.makerspace_linked", target=row,
        meta={"makerspace_id": makerspace.pk},
    )
    from apps.managed_hosting.hosting_type import HOSTED, set_type
    set_type(actor, makerspace, HOSTED, reason="hosting_request")
    return row


@transaction.atomic
def request_changes(actor, row_id, note):
    """X31: ask the applicant for changes; a fresh status link goes to them (#47: control only)."""
    require_superadmin(actor)
    note = clean_reason(note)
    row = _locked(pk=row_id)
    _transition(row, S.CHANGES_REQUESTED)
    now = timezone.now()
    row.changes_note, row.changes_requested_at = note, now
    raw = rotate_access_token(row, now)
    row.save(update_fields=["status", "changes_note", "changes_requested_at", "access_token_digest",
                            "verification_expires_at", "updated_at"])
    HostingRequestRevision.objects.create(request=row, kind="changes_requested", note=note, actor=actor)
    audit.record(actor, "hosting_request.changes_requested", target=row, meta={})
    notifications.schedule_changes_requested(row, raw)
    return row


@transaction.atomic
def resend_link(actor, row_id):
    require_superadmin(actor)
    row = _locked(pk=row_id)
    if row.redacted_at or row.status not in (S.PENDING_VERIFICATION, S.CHANGES_REQUESTED):
        raise HostingRequestConflict(gettext("This request has no applicant link to resend."))
    refuse_quick_repeat(row)
    raw = rotate_access_token(row, timezone.now())
    row.save(update_fields=["access_token_digest", "verification_expires_at", "updated_at"])
    audit.record(actor, "hosting_request.link_resent", target=row, meta={"status": row.status})
    schedule = notifications.schedule_verify if row.status == S.PENDING_VERIFICATION else notifications.schedule_changes_requested
    schedule(row, raw)
    return row


@transaction.atomic
def resubmit(raw_access_token, data, note=""):
    """The applicant's edit after a request for changes; back to review, history kept."""
    from django.conf import settings
    if not getattr(settings, "HOSTING_REQUEST_RESUBMIT_ENABLED", True):
        raise Http404()
    row = _locked(access_token_digest=tokens.digest(raw_access_token))
    if row.status != S.CHANGES_REQUESTED:
        raise HostingRequestConflict()
    if row.verification_expires_at is not None and row.verification_expires_at <= timezone.now():
        raise HostingLinkExpired()
    changed = []
    for name in RESUBMIT_FIELDS:
        if name in data:
            value = str(data[name] or "").strip()
            if value != getattr(row, name):
                setattr(row, name, value)
                changed.append(name)
    _transition(row, S.SUBMITTED)
    row.changes_note, row.changes_requested_at = "", None
    row.save()
    HostingRequestRevision.objects.create(request=row, kind="resubmitted", note=str(note or "").strip()[:2000],
                                          changed_fields=changed)
    audit.record(None, "hosting_request.resubmitted", target=row, meta={"changed_fields": changed})
    notifications.schedule_new(row)
    return row

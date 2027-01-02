"""Print subjects and foreign photo sources are declared before any row lock."""
from django.utils.translation import gettext
from contextlib import contextmanager
from dataclasses import dataclass

from apps.events.credentials.boundary import event_command
from apps.events.credentials.errors import ProgrammeConflict
from apps.events.credentials.scopes import registrations
from apps.events.event_permissions import CHECK_IN
from apps.events.profile_photos.models import EventMemberPresentation
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_profiles import MemberProfile


def source_admission(event, job, actor):
    """Only authority/job metadata may be read before recipient decryption."""
    from django.shortcuts import get_object_or_404
    from django.utils import timezone
    from rest_framework.exceptions import NotFound
    from apps.events import event_authority
    from apps.events.credentials.workflow import current, require_eligible
    from apps.events.models_registration import EventRegistration
    from apps.events.services_preflight import fresh_actor
    from apps.makerspaces.guards import require_module
    from .print_models import BadgePrintJob
    live = fresh_actor(actor) if actor is not None else None
    if live is not None:
        event_authority.require(live, event, CHECK_IN)
    row = get_object_or_404(BadgePrintJob, pk=job.pk, event=event)
    if live is None:
        if not job.render_token or row.render_token != job.render_token:
            raise ProgrammeConflict(code="print_claim_changed")
    elif (min(row.expires_at, job.expires_at) <= timezone.now()
            or "cancelled" in (row.state, job.state) or event.status not in ("published", "completed")):
        raise NotFound()
    if row.registration_ids != job.registration_ids:
        raise ProgrammeConflict(code="subject_changed")
    require_module(event.makerspace, "events")
    if live is None:
        return
    manager = event_authority.can_manage_grants(live, event)
    rows = EventRegistration.objects.filter(event=event, pk__in=row.registration_ids)
    if rows.count() != len(row.registration_ids):
        raise NotFound()
    for registration in rows:
        require_eligible(event, registration)
        if not manager and registration.status != "attended":
            raise NotFound()
        credential = current(registration)
        if not credential or not row.resources.filter(kind="qr", registration=registration, credential=credential).exists():
            raise ProgrammeConflict(code="credential_changed")


def selections(event_id, member_ids):
    return tuple(EventMemberPresentation.objects.filter(event_id=event_id, member_id__in=member_ids)
        .order_by("pk").values_list("pk", "version", "selected_profile_id", "selected_membership_id"))


@dataclass(frozen=True)
class PrintScope:
    registrations: object
    selections: tuple
    profiles: tuple

    @property
    def account_ids(self):
        return self.registrations.account_ids

    @property
    def tenant_ids(self):
        return tuple(sorted({row[2] for row in self.profiles}))

    def revalidate(self, event):
        self.registrations.revalidate(event)
        current = selections(event.pk, self.account_ids)
        profiles = tuple(MemberProfile.objects.filter(pk__in=[row[0] for row in self.profiles])
            .order_by("pk").values_list("pk", "membership_id", "membership__makerspace_id"))
        if current != self.selections or profiles != self.profiles:
            raise ProgrammeConflict(gettext("Print source changed. Retry preparation."), code="photo_source_changed")


def prepare_scope(event_id, registration_ids):
    scope = registrations(event_id, registration_ids, prepare_names=True)
    selected = selections(event_id, scope.account_ids)
    profiles = tuple(MemberProfile.objects.filter(pk__in=[row[2] for row in selected if row[2]])
        .order_by("pk").values_list("pk", "membership_id", "membership__makerspace_id"))
    return PrintScope(scope, selected, profiles)


@contextmanager
def print_command(job, *, actor):
    from apps.events.models_event import Event
    from apps.events.services_capabilities import admit_capabilities
    target = Event.objects.select_related("makerspace").get(pk=job.event_id)
    def admission(fresh):
        source_admission(fresh, job, actor)
    admit_capabilities(target, "certificates.print_boundary.print_command", actor=actor, revalidate=admission)
    if actor is None:
        # Failure is bound to the live render claim and has no recipient projection.
        with event_command(job.event_id, revalidate=admission,
                command="certificates.print_boundary.print_command") as (event, _):
            yield event, None, None
        return
    scope = prepare_scope(job.event_id, job.registration_ids)
    def revalidate(fresh):
        admission(fresh)
        scope.revalidate(fresh)
    with event_command(job.event_id, actor=actor, permission=CHECK_IN,
            tenant_ids=scope.tenant_ids, account_ids=scope.account_ids,
            revalidate=revalidate, command="certificates.print_boundary.print_command") as (event, actor):
        list(MakerspaceMembership.objects.select_for_update().filter(
            pk__in=[row[1] for row in scope.profiles]).order_by("pk"))
        list(MemberProfile.objects.select_for_update().filter(
            pk__in=[row[0] for row in scope.profiles]).order_by("pk"))
        scope.revalidate(event)
        yield event, actor, scope.registrations

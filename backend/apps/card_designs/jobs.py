"""Queue, inspect, cancel and download card jobs (#133). The heavy part is `job_runner`.

Scopes: `member_cards` (a space's member cards), `id_programme` (one programme) and
`event` (one event's ID cards). Bulk outputs are capped at 1000 cards per PDF and 300
per ZIP; one bulk job runs per space at a time; a repeated request with the same
inputs returns the same job (idempotency key).
"""
from django.utils.translation import gettext
import hashlib
import json
from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.core.lock_order import lock_makerspaces
from apps.accounts import rbac
from apps.accounts.pii_presentation import is_platform_superadmin, require_pii_access
from apps.audit import services as audit

from .models import CardJob
from .models_jobs import BULK_KINDS
from .default_templates import REVISION as TEMPLATE_REVISION

RESULT_TTL = timedelta(days=7)
CAPS = {"bulk_sheet": 1000, "bulk_per_person": 1000, "zip": 300, "email": 2000, "wallet_update": 5000}
SCOPE_KINDS = {"member_cards": "member_card", "id_programme": "programme_card", "event": "event_card",
              "staff_cards": "staff_card"}
STAFF_KINDS = ("bulk_sheet", "bulk_per_person", "zip", "email")


def holder_kind(job):
    return SCOPE_KINDS[job.scope]


def _key(kind, scope, scope_id, targets, params, revision, requester_id=None):
    if kind in BULK_KINDS:
        revision = {"designs": revision, "templates": TEMPLATE_REVISION}
    raw = json.dumps([kind, scope, scope_id, sorted(targets), params, revision], sort_keys=True, default=str)
    if requester_id is not None:
        raw = f"{requester_id}:{raw}"
    return hashlib.sha256(raw.encode()).hexdigest()


def clean_params(kind, params):
    params = dict(params or {})
    selection = {"include_revoked": True} if params.get("include_revoked") and kind in (*BULK_KINDS, "email") else {}
    if kind == "bulk_sheet":
        if params.get("paper", "a4") not in ("a4", "letter", "per_card") or params.get("order", "duplex") not in (
                "duplex", "fronts_then_backs"):
            raise ValidationError({"params": gettext("Choose A4, Letter or one card per page, and duplex or fronts then backs.")})
        return {**selection, "paper": params.get("paper", "a4"), "order": params.get("order", "duplex"),
                "crop_marks": bool(params.get("crop_marks", True))}
    if kind == "email":
        return {**selection, "explicit": bool(params.get("explicit", False))}
    if kind == CardJob.Kind.PHOTO_CLEANUP:
        return {"source_key": params["source_key"]} if "source_key" in params else {}
    if kind == CardJob.Kind.PROGRAMME_INVITES:
        return {"import_id": params.get("import_id")}
    return selection


def check_target_count(kind, count):
    if not count:
        raise ValidationError({"targets": gettext("No cards match this selection.")})
    cap = CAPS.get(kind)
    if cap and count > cap:
        raise ValidationError({"targets": gettext('One job holds at most {cap} cards; this selection has {value}. Narrow the filter or split it.').format(cap=cap, value=count)})


def select_targets(actor, makerspace, kind, ids):
    require_pii_access(actor, makerspace.pk)
    cap = CAPS[kind]
    targets = list(ids[:cap + 1])
    if len(targets) > cap:
        check_target_count(kind, max(len(targets), ids.count()))
    return targets


@transaction.atomic
def enqueue(actor, makerspace, kind, *, scope, scope_id=None, targets, params=None, revision=None):
    if kind not in CardJob.Kind.values or scope not in SCOPE_KINDS:
        raise ValidationError({"kind": gettext("Unknown card job.")})
    if kind in STAFF_KINDS:
        require_pii_access(actor, makerspace.pk)
    targets = sorted({int(value) for value in targets})
    check_target_count(kind, len(targets))
    params = clean_params(kind, params)
    requester_id = actor.pk if actor else None
    key = _key(kind, scope, scope_id, targets, params, revision, requester_id)
    event = None
    if scope == "event" and kind in STAFF_KINDS:
        from apps.events.id_cards import require_live_output
        from apps.events.models import Event
        from apps.events.services_core import lock_event_parent

        seed = Event.objects.filter(pk=scope_id, makerspace=makerspace).first()
        strength = "update" if kind in BULK_KINDS else "no_key"
        event = lock_event_parent(seed, strength=strength).first() if seed is not None else None
        if event is None:
            raise NotFound()
        require_live_output(event)
    else:
        lock_makerspaces((makerspace.pk,), role="write")
    own_jobs = CardJob.objects.filter(makerspace=makerspace, kind=kind, requested_by_id=requester_id)
    event_print = event is not None and kind in BULK_KINDS
    intent_key = key
    same_intent = Q(idempotency_key=key)
    if event_print:
        same_intent |= Q(params__event_print_intent=key)
    existing = own_jobs.filter(same_intent).order_by("-pk").first()
    if existing is None and requester_id is not None:
        legacy_key = _key(kind, scope, scope_id, targets, params, revision)
        existing = own_jobs.filter(idempotency_key=legacy_key).first()
    if existing is not None and (not existing.finished or existing.state == CardJob.State.SUCCEEDED
                                 and existing.result_expires_at and existing.result_expires_at > timezone.now()):
        return existing, False
    if existing is not None:
        key = _key(kind, scope, scope_id, targets, params, f"{revision}:{timezone.now().isoformat()}", requester_id)
    if event_print:
        from apps.events.badge_prints import check_print_start
        check_print_start(event, adding=len(targets))
    if kind in BULK_KINDS and CardJob.objects.filter(makerspace=makerspace, kind__in=BULK_KINDS,
                                                     state__in=("queued", "running")).exists():
        replay = own_jobs.filter(idempotency_key=key).first()
        if replay is not None:
            return replay, False
        raise ValidationError({"detail": gettext("Another print job is running for this space. Wait for it or cancel it.")})
    if event_print:
        # Jobs that were already queued by older releases accounted for prints at enqueue.
        params.update(receipts_on_success=True, event_print_intent=intent_key, print_receipt_namespace=uuid4().hex)
    try:
        with transaction.atomic():
            job = CardJob.objects.create(makerspace=makerspace, kind=kind, scope=scope, scope_id=scope_id,
                                         requested_by=actor, params=params, targets=targets, total=len(targets),
                                         idempotency_key=key)
    except IntegrityError:
        replay = own_jobs.filter(idempotency_key=key).first()
        if replay is not None:
            return replay, False
        raise ValidationError({"detail": gettext("Another print job is running for this space.")}) from None
    audit.record(actor, "card_job.queued", makerspace=makerspace, target=job,
                 meta={"job_id": job.pk, "kind": kind, "count": len(targets), "scope": scope})
    from .tasks import dispatch
    # Eager Celery would send invitations inside the web request. The existing sweep picks up the durable row.
    if kind != CardJob.Kind.PROGRAMME_INVITES or not settings.CELERY_TASK_ALWAYS_EAGER:
        transaction.on_commit(lambda: dispatch(job.pk), robust=True)
    return job, True


def requester_can_manage(job):
    """Re-check staff exports against their original tenant and subject."""
    from apps.accounts.models import User
    actor = User.objects.filter(pk=job.requested_by_id).first()
    if (actor is None or not actor.is_active or actor.access_status != "active"
            or actor.retired_at is not None or actor.must_change_password):
        return False
    if job.scope == "member_cards":
        if not rbac.can(actor, rbac.Action.MANAGE_MEMBER_CARDS, job.makerspace_id):
            return False
        from apps.makerspaces.models import MemberCard
        from .job_targets_filter import narrow_cards
        rows = MemberCard.objects.filter(makerspace_id=job.makerspace_id, pk__in=job.targets)
        scoped = narrow_cards(rows, actor, job.makerspace_id)
        return scoped is rows or scoped.count() == len(set(job.targets))
    if job.scope == "staff_cards":
        from apps.makerspaces.member_unit_scope import holds_space_wide
        from .staff_card_access import MANAGE
        return holds_space_wide(actor, job.makerspace_id, MANAGE)
    if job.scope == "id_programme":
        from apps.id_programmes.access import can_manage
        from apps.id_programmes.models import IdProgramme
        programme = IdProgramme.objects.filter(pk=job.scope_id, makerspace_id=job.makerspace_id).first()
        return programme is not None and can_manage(actor, programme)
    if job.scope == "event":
        from apps.events import event_authority
        from apps.events.event_permissions import EDIT_DETAILS
        from apps.events.models import Event
        event = Event.objects.select_related("makerspace").filter(pk=job.scope_id, makerspace_id=job.makerspace_id).first()
        if event is None or not event_authority.can(actor, event, EDIT_DETAILS):
            return False
        from apps.events import unit_scope
        from apps.events.models import EventIdCard
        rows = EventIdCard.objects.filter(event=event, pk__in=job.targets)
        # A role limited to one unit after queueing no longer holds a file with other units' people (2196).
        scoped = unit_scope.narrow(rows, actor, job.makerspace_id, "registration__member_id")
        return scoped is rows or scoped.count() == len(set(job.targets))
    return False


def needs_staff_authority(job):
    return job.kind in (*STAFF_KINDS, CardJob.Kind.PROGRAMME_INVITES)


def visible_to(actor, job):
    """The requester only, plus the platform superadmin (Lane D surface)."""
    if not actor or (job.requested_by_id != actor.pk and not is_platform_superadmin(actor)):
        return False
    if not needs_staff_authority(job):
        return True
    from .holders import registered
    from .switches import scope_enabled
    return holder_kind(job) in registered() and scope_enabled(job) and requester_can_manage(job)


def my_jobs(actor, scope, scope_id, limit=20):
    """The actor's own latest jobs for one programme or event (the list the page polls)."""
    from .serializers import CardJobSerializer
    rows = CardJob.objects.filter(scope=scope, scope_id=scope_id, requested_by=actor).select_related("makerspace").order_by("-created_at")[:limit]
    return CardJobSerializer([job for job in rows if visible_to(actor, job)], many=True).data


def get_any(actor, job_id):
    job = CardJob.objects.select_related("makerspace").filter(pk=job_id).first()
    if job is None or not visible_to(actor, job):
        raise NotFound()
    return job


def get_for(actor, makerspace, job_id):
    job = CardJob.objects.filter(makerspace=makerspace, pk=job_id).first()
    if job is None or not visible_to(actor, job):
        raise NotFound()
    return job


@transaction.atomic
def cancel(actor, job):
    lock_makerspaces((job.makerspace_id,), role="write")
    job = CardJob.objects.select_for_update().get(pk=job.pk)
    if job.finished:
        return job
    job.state, job.finished_at = CardJob.State.CANCELLED, timezone.now()
    job.save(update_fields=["state", "finished_at"])
    audit.record(actor, "card_job.cancelled", makerspace=job.makerspace, target=job, meta={"job_id": job.pk})
    from .job_outputs import discard_parts
    transaction.on_commit(lambda: discard_parts(job.pk), robust=True)
    return job


def result_link(actor, job):
    from .storage import signed_url
    job = get_any(actor, job.pk if isinstance(job, CardJob) else job)
    if job.state != CardJob.State.SUCCEEDED or not job.result_key:
        raise ValidationError({"detail": gettext("This job has no file to download.")})
    if job.result_expires_at and job.result_expires_at <= timezone.now():
        raise ValidationError({"detail": gettext("This file has expired. Run the job again.")})
    if job.scope == "event" and job.kind in BULK_KINDS:
        from apps.events.id_cards import require_live_output
        from apps.events.models import Event

        event = Event.objects.filter(pk=job.scope_id, makerspace_id=job.makerspace_id).first()
        if event is None:
            raise NotFound()
        require_live_output(event)
    require_pii_access(actor, job.makerspace_id)
    extension = {"application/zip": "zip", "application/pdf": "pdf"}.get(job.result_content_type, "bin")
    url = signed_url(job.result_key, filename=f"cards-{job.pk}.{extension}")
    with transaction.atomic():
        lock_makerspaces((job.makerspace_id,), role="write")
        audit.record(actor, "card_job.result_downloaded", makerspace=job.makerspace, target=job, meta={"job_id": job.pk})
    return url

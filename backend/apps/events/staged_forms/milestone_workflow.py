"""Shortlist publication is checklist history, never an admission transition."""
from django.utils import timezone
from apps.events import unit_scope
from apps.events import event_authority
from apps.events.hackathons.admission_models import HackathonConfig
from apps.payments.event_payouts.errors import require
from .milestone_models import EventStageMilestone
from .transactions import command
from .trigger_service import resolve_participant


def shortlist_permission(event_id):
    hackathon = HackathonConfig.objects.filter(event_id=event_id, enabled=True).exists()
    return "review_applications" if hackathon else "manage_registrations"


def shortlist(*, event_id, actor, data):
    permission = shortlist_permission(event_id)
    owners = tuple(sorted(set(data["participant_ids"])))
    require(0 < len(owners) <= 100, "invalid_participant_selection", status=400)
    with command(event_id=event_id, actor=actor, data=data, action="stage.shortlist", permission=permission,
                 account_ids=owners) as ctx:
        live_permission = shortlist_permission(ctx.event.pk)
        if live_permission != permission:
            event_authority.require(ctx.actor, ctx.event, live_permission)
        for owner_id in owners:  # decision 2237: a unit-limited organiser shortlists their own unit only
            unit_scope.require(ctx.actor, ctx.event.makerspace_id, owner_id)
        if ctx.replay:
            return ctx.replay
        require(data["expected_version"] == ctx.event.version, "stale_version")
        ids = []
        for owner_id in owners:
            subject = resolve_participant(event=ctx.event, owner_id=owner_id)
            require(subject.application is not None or subject.registration is not None, "invalid_subject", status=404)
            marker = EventStageMilestone.objects.select_for_update().filter(event=ctx.event, member_id=owner_id,
                kind="shortlisted", withdrawn_at__isnull=True).first()
            if data["published"] and marker is None:
                marker = EventStageMilestone.objects.create(event=ctx.event, member_id=owner_id,
                    application=subject.application, registration=None if subject.application else subject.registration,
                    published_by=ctx.actor, published_at=timezone.now())
                from .milestone_notices import enqueue_locked
                enqueue_locked(marker)
            elif not data["published"] and marker:
                marker.withdrawn_at, marker.version = timezone.now(), marker.version + 1
                marker.save(update_fields=["withdrawn_at", "version"])
            if marker:
                ids.append(marker.pk)
                ctx.audit("event.stage_form.shortlist_published" if data["published"] else "event.stage_form.shortlist_withdrawn",
                    marker, milestone_id=marker.pk, reason_code=data["reason_code"])
            if data["published"] and marker:
                from .definition_models import EventStageForm
                from .stage_workflow import activate_locked
                for definition in EventStageForm.objects.select_for_update().filter(event=ctx.event,
                    state="published", stage="shortlisted").order_by("pk"):
                    activate_locked(definition=definition, subject=subject, locks=ctx.locks)
        ctx.event.version += 1
        ctx.event.save(update_fields=["version"])
        ctx.audit("event.stage_form.shortlist_command", ctx.event, milestone_ids=ids, published=data["published"])
        return ctx.finish(ctx.event, milestone_ids=ids)

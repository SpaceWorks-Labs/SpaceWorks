"""D02 family lane C (1/2): broadcasts and submission stages, seeded through the real writers.

``HOOKS``  = {route template: builder(world, operation, actor)} prepares state before the request.
``VALUES`` = {route template: values(world, operation, serializer, bindings)} supplies the body facts
that only the prepared state knows (a fingerprint, a team id); the caller filters them to the
serializer's declared fields. Both are keyed by the exact mounted template (longest prefix wins).
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d02_workflow_worlds import submission

ADMIN = "/api/v1/admin/events/<int:pk>/"
BROADCASTS = ADMIN + "broadcasts/<int:campaign_id>/"
STAGES = ADMIN + "submission-stages/"
STAGE = STAGES + "<int:stage_id>/"


# ---- broadcasts -----------------------------------------------------------------------------------
def _post(world, path, body, **headers):
    response = world.clients["browser"].post(path, body, format="json", **headers)
    assert response.status_code in (200, 201), (path, response.status_code, getattr(response, "data", None))
    return response.data


def composer(world, operation, actor):
    """A real v2 composer draft and a sender-owned preview, made through the HTTP entry that holds
    the events admission grant (calling create_preview outside a request raises EventsAdmissionRequired)."""
    from apps.events.models_broadcasts import EventBroadcast, EventBroadcastPreview
    event = world.objects["event"]
    base = f"/api/v1/admin/events/{event.pk}/broadcasts/"
    draft = _post(world, base, {"subject": "D02 broadcast", "body": "Hello {{ name }}", "render_schema_version": 2,
                                "statuses": ["registered"], "attendance": "any", "design": "classic", "ctas": []},
                  HTTP_IDEMPOTENCY_KEY=str(uuid4()))
    campaign = EventBroadcast.objects.get(pk=draft["id"])
    if not EventBroadcastPreview.objects.filter(campaign=campaign, created_by=actor).exists():
        _post(world, f"{base}{campaign.pk}/preview/", {"operation_id": str(uuid4()), "expected_version": campaign.version})
    campaign.refresh_from_db()
    world.objects.update(campaign=campaign, **{"events.EventBroadcast": campaign})


def verified_composer(world, operation, actor):
    """A self-test is only sent to the sender's own VERIFIED email (broadcast_test.py:30)."""
    from django.utils import timezone
    if not actor.email_verified_at:
        actor.email_verified_at = timezone.now()
        actor.save(update_fields=["email_verified_at"])
    composer(world, operation, actor)


# ---- submission stages ----------------------------------------------------------------------------
def _plan(world, stages):
    from apps.events.submissions import stage_service
    from apps.events.submissions.models_stages import SubmissionStage
    from apps.events.submissions.serializers_stages import StagePlanInput
    event = world.objects["event"]
    current = list(SubmissionStage.objects.filter(event=event).order_by("position"))
    plan = StagePlanInput(data={"operation_id": str(uuid4()), "expected_fingerprint": stage_service.fingerprint(current),
                                "stages": stages})
    plan.is_valid(raise_exception=True)
    stage_service.replace(actor=world.actor, event_id=event.pk, data=dict(plan.validated_data))


def stage_world(world, operation, actor):
    """A submitted, eligible project on stage 1 (the shared submission seed)."""
    submission(world)
    world.objects["event"].refresh_from_db()


def shortlist_world(world, operation, actor):
    """Stage 1 gains a shortlist gate and a second stage, as the editor's own replace command does."""
    from apps.events.submissions.models_stages import SubmissionStage
    submission(world)
    event = world.objects["event"]
    first = SubmissionStage.objects.get(event=event, position=1)
    if not first.shortlist_after:
        opens = event.ends_at - timedelta(minutes=30)
        _plan(world, [
            {"id": first.pk, "name": first.name, "content_mode": first.content_mode, "deadline": opens.isoformat(),
             "shortlist_after": True, "shortlist_label": "Finalists"},
            {"name": "D02 finals", "content_mode": "presentation", "deadline": event.ends_at.isoformat()}])
    world.objects["stage"] = SubmissionStage.objects.get(event=event, position=1)
    event.refresh_from_db()


def published_world(world, operation, actor):
    """Publish needs the applied shortlist the product's own apply writes."""
    from apps.events.submissions import stage_shortlists
    shortlist_world(world, operation, actor)
    stage, project = world.objects["stage"], world.objects["submission"]
    values = {"selection": "manual", "submission_ids": [project.pk]}
    if not stage.shortlists.exists():
        fingerprint = stage_shortlists.preview(actor=world.actor, event_id=world.objects["event"].pk,
                                               stage_id=stage.pk, values=values)["fingerprint"]
        stage_shortlists.apply(actor=world.actor, event_id=world.objects["event"].pk, stage_id=stage.pk,
                               values={**values, "operation_id": uuid4(), "fingerprint": fingerprint})
    world.objects["shortlist"] = stage.shortlists.order_by("-pk").first()


def _plan_values(world, fields):
    from apps.events.submissions import stage_service
    from apps.events.submissions.models_stages import SubmissionStage
    stages = list(SubmissionStage.objects.filter(event=world.objects["event"]).order_by("position"))
    rows = [{"id": s.pk, "name": s.name, "content_mode": s.content_mode,
             "deadline": s.deadline.isoformat() if s.deadline else None, "shortlist_after": s.shortlist_after,
             "shortlist_label": s.shortlist_label} for s in stages]
    return {"expected_fingerprint": stage_service.fingerprint(stages), "stages": rows}


def _extension_values(world, fields):
    event = world.objects["event"]
    return {"team_id": world.objects["hackathon_team"].pk, "until": (event.ends_at - timedelta(minutes=5)).isoformat(),
            "reason": "D02 reviewed extension"}


def _triage_values(world, fields):
    return {"submission_ids": [world.objects["submission"].pk], "triage": "eligible", "reason": "D02 reviewed triage"}


def _apply_values(world, fields):
    from apps.events.submissions import stage_shortlists
    stage, project = world.objects["stage"], world.objects["submission"]
    values = {"selection": "manual", "submission_ids": [project.pk]}
    plan = stage_shortlists.preview(actor=world.actor, event_id=world.objects["event"].pk, stage_id=stage.pk, values=values)
    return {**values, "fingerprint": plan["fingerprint"]}


def _publish_values(world, fields):
    return {"shortlist_id": world.objects["shortlist"].pk}


HOOKS = {
    BROADCASTS: composer, BROADCASTS + "preview/": composer, BROADCASTS + "schedule/": composer,
    BROADCASTS + "send/": composer, BROADCASTS + "test/": verified_composer,
    STAGES: stage_world, STAGE + "extensions/": stage_world, STAGE + "triage/": stage_world,
    STAGE + "shortlist/apply/": shortlist_world, STAGE + "shortlist/publish/": published_world,
}
VALUES = {
    STAGES: lambda world, operation, serializer, bindings: _plan_values(world, serializer),
    STAGE + "extensions/": lambda world, operation, serializer, bindings: _extension_values(world, serializer),
    STAGE + "triage/": lambda world, operation, serializer, bindings: _triage_values(world, serializer),
    STAGE + "shortlist/apply/": lambda world, operation, serializer, bindings: _apply_values(world, serializer),
    STAGE + "shortlist/publish/": lambda world, operation, serializer, bindings: _publish_values(world, serializer),
}

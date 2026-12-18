"""Pointer cycles are made by their writers, never by fabricated snapshots/digests."""
from uuid import uuid4


def envelope(version=0, **values):
    return {"operation_id": str(uuid4()), "expected_version": version, **values}


FILE_QUESTION = {"id": "attachment", "type": "file", "label": "Attachment", "required": False,
                 "file": {"purpose": "stage_form_file", "max_files": 2, "max_bytes_each": 10485760}}


def staged(world, file_question=False):
    from apps.events.staged_forms import stage_workflow as flow
    from apps.events.staged_forms.definition_models import EventStageForm
    from apps.events.staged_forms.response_models import StageFormResponse
    from apps.events.staged_forms.tasks import reconcile_event

    if "stage_assignment" in world.objects:
        return
    event, actor = world.objects["event"], world.actor
    first = flow.configure(event_id=event.pk, actor=actor, data=envelope(settings={
        "slug": "d02-workflow", "title": "D02 workflow form", "stage": "application",
        "due_after_seconds": 86400, "lock_on_next_stage": False, "reminder_offsets": []}))
    row = EventStageForm.objects.get(pk=first["id"])
    schema = {"schema_version": 2, "form_id": str(row.form_id), "revision": 1,
              "questions": [{"id": "answer", "type": "short_text", "label": "Answer", "required": True},
                            *([FILE_QUESTION] if file_question else [])]}
    flow.configure(event_id=event.pk, actor=actor, stage_form_id=row.pk,
                   data=envelope(row.version, settings={}, schema=schema))
    row.refresh_from_db()
    flow.transition(event_id=event.pk, actor=actor, stage_form_id=row.pk, publish=True, data=envelope(row.version))
    # This participant passed the trigger before publication. The ordinary
    # sweep intentionally excludes them; use the explicit reviewed catch-up.
    from datetime import timedelta
    from django.utils import timezone
    row.refresh_from_db()
    preview = flow.request_activation(event_id=event.pk, actor=actor, stage_form_id=row.pk,
        data=envelope(row.version, preview=True, participant_ids=[actor.pk]))
    assert preview == {"preview": True, "eligible_participant_ids": [actor.pk]}
    flow.request_activation(event_id=event.pk, actor=actor, stage_form_id=row.pk,
        data=envelope(row.version, preview=False, confirmed=True, participant_ids=[actor.pk],
                      due_at=timezone.now() + timedelta(days=1)))
    # This is the actual bounded worker, with its own admission, key preparation,
    # fence declaration, assignment policy snapshot, response and audit writers.
    reconcile_event(event.pk)
    row.refresh_from_db()
    assignment = row.assignments.get(owner_member_id=actor.pk)
    response = StageFormResponse.objects.get(assignment=assignment)
    world.objects.update(stage_form=row, stage_assignment=assignment, response=response,
                         form_revision=row.current_revision)
    event.refresh_from_db()


def submission(world, *, submitted=True, team=None, team_actor=None):
    from apps.events.submissions.workflow import command
    from apps.events.submissions.models_projects import HackathonSubmission
    from apps.events.submissions.models_stages import SubmissionStage
    from apps.events.submissions.moderation import triage

    if "submission" in world.objects:
        project = world.objects["submission"]
        if not submitted or project.current_snapshot_id:
            return
    event, team = world.objects["event"], team or world.objects["hackathon_team"]
    team_actor = team_actor or world.actor
    project = HackathonSubmission.objects.filter(event=event, team=team).first()
    if project is None:
        from apps.events.submissions import stage_service
        from apps.events.submissions.serializers_stages import StagePlanInput
        stages = list(SubmissionStage.objects.filter(event=event).order_by("position"))
        plan = StagePlanInput(data={"operation_id": str(uuid4()),
            "expected_fingerprint": stage_service.fingerprint(stages), "stages": [{
                "id": stages[0].pk, "name": "D02 presentation", "content_mode": "presentation",
                "deadline": event.ends_at.isoformat()}]})
        plan.is_valid(raise_exception=True)
        stage_service.replace(actor=world.actor, event_id=event.pk, data=dict(plan.validated_data))
        saved = command(actor=team_actor, event_id=event.pk, team_id=team.pk, operation_id=str(uuid4()),
            expected_version=0, action="save", data={"title": "D02 project", "description": "A real frozen project",
                "ai_declaration": {"used": False, "details": ""},
                "reuse_declaration": {"used": False, "details": ""}})
        project = HackathonSubmission.objects.get(pk=saved["id"])
    if not (project.ai_declaration and project.reuse_declaration):
        # A draft an upload route opened has no declarations yet, and a submit refuses declaration_required: declare, as the
        # participant's own save does.
        command(actor=team_actor, event_id=event.pk, team_id=team.pk, operation_id=str(uuid4()),
                expected_version=project.version, action="save", data={
                    "ai_declaration": {"used": False, "details": ""}, "reuse_declaration": {"used": False, "details": ""}})
        project.refresh_from_db()
    world.objects.update(submission=project, stage=SubmissionStage.objects.get(event=event, position=1))
    if submitted and not project.current_snapshot_id:
        command(actor=team_actor, event_id=event.pk, team_id=team.pk, operation_id=str(uuid4()),
                expected_version=project.version, action="submit")
        project.refresh_from_db()
        triage(actor=world.actor, event_id=event.pk, submission_id=project.pk, operation_id=str(uuid4()),
               expected_version=project.version, triage="eligible", reason="D02 reviewed project")
        project.refresh_from_db()
        world.objects["snapshot"] = project.current_snapshot
    event.refresh_from_db()


_SEEDED = set()


def for_operation(operation, world):
    """One domain seed per family; unsupported action states still fail the control."""
    owner = operation.view_key
    # D02 dispatch AND D07 prepare_family both call here for one test; every builder below makes
    # fixed-name rows (peers, applications, stage forms), so the second call must be a no-op.
    event, actor = world.objects.get("event"), world.actor
    from tests.census.adapters.d02_family_hooks import no_seed, run as run_family_hook, run_first
    skip_seed = no_seed(operation)
    ran_first = run_first(operation, world)  # HOOKS_FIRST builders precede the default seed (and may seed it).
    if skip_seed and ran_first:
        world.objects["event"].refresh_from_db()
        return
    marker = (getattr(world.space, "pk", None), getattr(actor, "pk", None), getattr(event, "pk", None), owner)
    if marker in _SEEDED and event is not None:
        event.refresh_from_db()
        return
    _SEEDED.add(marker)
    if owner == "apps.shop.views_staff_pos.ShopPosSaleView":
        from apps.shop.services_catalogue import move_stock
        # Restock the real retained variant so the first desk sale can consume it.
        move_stock(world.objects["shop_variant"], actor=actor, kind="restock", quantity=1, reason="D02 POS sale")
    elif owner == "apps.events.views_ticketing_orders.MemberEventOrderCreateView":
        from apps.events.ticketing import create_ticket
        # A public ticket supports either quantity without the one-seat restriction on member tickets.
        world.objects["d02_order_ticket"] = create_ticket(event, actor=actor, name="D02 order ticket", amount=0)
    elif owner.startswith("apps.events.staged_forms."):
        # The create-upload route needs a file question on the pinned revision (upload_commands.py:71-73).
        staged(world, file_question=operation.path.endswith("/files/"))
    elif owner.startswith("apps.events.submissions."):
        # A submit command requires a genuine draft, moderation needs its snapshot.
        cls = getattr(operation.callback, "cls", None)
        submission(world, submitted=getattr(cls, "action", "") != "submit" and "EntryFeeView" not in owner)
    elif owner.startswith("apps.events.judging."):
        from tests.census.adapters.d02_judging_world import judging
        label = owner.rsplit(".", 1)[-1]
        state = {"RoundDetail": "draft", "RoundOpen": "draft", "RoundAssign": "open",
                 "RoundClose": "open", "RoundFinalize": "closed", "NextProject": "open",
                 "AssignmentScore": "open", "AssignmentRank": "open", "AssignmentDetail": "open",
                 "PairwiseNext": "open", "PairwiseCompare": "open", "PairwiseSkip": "open",
                 "PairwiseRecuse": "open"}.get(label, "finalized")  # round 14 lane D: the judge's own routes
        judging(world, finalized=state == "finalized" and label != "ResultsFinalize",
                published=label not in {"ResultsPublish", "ResultsCorrect"} and not label.startswith("Finalist"),
                round_state=state,
                as_judge=label in {"NextProject", "AssignmentScore", "AssignmentRank", "AssignmentDetail", "PairwiseNext",
                                   "PairwiseCompare", "PairwiseSkip", "PairwiseRecuse"},
                mode="top3" if label == "AssignmentRank" else (
                    "pairwise" if label.startswith("Pairwise") else "weighted_1_5"))
    elif owner.startswith("apps.events.contributions."):
        from tests.census.adapters.d02_contribution_world import contributions
        contributions(operation, world)
    elif owner.startswith("apps.events.mentoring."):
        from tests.census.adapters.d02_mentoring_world import mentoring
        mentoring(operation, world)
    elif owner.startswith(("apps.event_reimbursements.", "apps.payments.event_payouts.")):
        from tests.census.adapters.d07_grant_rows import grant_rows_for
        grant_rows_for(operation, world)
    elif owner.startswith("apps.events.hackathons."):
        from tests.census.adapters.d02_admission_world import admission
        admission(operation, world)
        from tests.census.adapters.d02_team_world import teams
        teams(operation, world)
    if not ran_first:
        run_family_hook(operation, world)
    world.objects["event"].refresh_from_db()

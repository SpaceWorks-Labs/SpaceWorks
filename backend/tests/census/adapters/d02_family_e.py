"""D02 round 8 family E: saved details, stage-form activation and role requirements (seeded through the real writers)."""
from uuid import uuid4

SAVED = "/api/v1/member/saved-details/<str:field_key>/"
ACTIVATE = "/api/v1/admin/events/<int:pk>/stage-forms/<int:stage_form_id>/activate/"
ROLES = "/api/v1/admin/events/<int:pk>/roles/<int:assignment_id>/"
COMPLETE = ROLES + "requirement-completions/"
OVERRIDE = ROLES + "requirement-overrides/"
REFERENCE = 7  # training/briefing ids are plain integers on the posting (requirements_workflow.py:31,56)
ADMIN = "/api/v1/admin/events/<int:pk>/"
MENTOR = ADMIN + "mentor-assignments/"
REVERSE = ADMIN + "prize-payouts/<int:payout_id>/reverse/"
FORM = ADMIN + "forms/<slug:form_key>/"
FIELD = "institution"


def saved_detail_world(world, operation, actor):
    """The member already saved one detail; the fixture factory cannot hold the account fence itself."""
    from apps.accounts.saved_details.models import MemberSavedDetail
    from apps.accounts.saved_details.workflow import change_detail
    if not MemberSavedDetail.objects.filter(user=actor, field_key=FIELD).exists():
        change_detail(actor.pk, FIELD, {"operation_id": uuid4(), "expected_version": 0,
                                        "value": "Maker College", "save_consent": True})
    world.objects["saved_detail"] = MemberSavedDetail.objects.get(user=actor, field_key=FIELD)


def _saved_values(world, operation, serializer, bindings):
    row = world.objects["saved_detail"]
    row.refresh_from_db()
    return {"expected_version": row.version, "value": "Maker Institute", "save_consent": True}


def _activate_values(world, operation, serializer, bindings):
    """A real activation (preview=False): previews write no receipt by design (stage_workflow.py:192)."""
    from datetime import timedelta
    from django.utils import timezone
    row = world.objects["stage_form"]
    row.refresh_from_db()
    return {"preview": False, "confirmed": True, "participant_ids": [world.actor.pk],
            "due_at": (timezone.now() + timedelta(days=2)).isoformat(), "expected_version": row.version}


def requirement_world(world, operation, actor):
    """The posting must LIST the requirement the command names (invalid_requirement/invalid_override otherwise)."""
    posting = world.objects["posting"]
    posting.requirements = {"training_ids": [REFERENCE], "briefing_ids": []}
    posting.save(update_fields=["requirements"])


def _requirement_values(world, operation, serializer, bindings):
    return {"kind": "training", "reference_id": REFERENCE, "shift_id": None,
            "reason": "D02 reviewed exception"}


def _mentor_values(world, operation, serializer, bindings):
    """assign compares expected_version with the EVENT's (assignment_workflow.py:90); the per-assignment routes
    under the same prefix keep their own row versions."""
    if operation.path not in {MENTOR, MENTOR + "assign/"}:
        return {}
    event = world.objects["event"]
    event.refresh_from_db()
    return {"expected_version": event.version, "team_ids": [world.objects["team"].pk], "mode": "round_robin"}


def _reverse_values(world, operation, serializer, bindings):
    return {"expected_version": 0}  # "Reversals use expected_version 0" (a reversal row has no prior version)


def _form_values(world, operation, serializer, bindings):
    """Registration is the built-in form key; an empty (null) editor document is the schema-less form."""
    if operation.path != FORM:  # the validate route sits under the same prefix
        return {}
    event = world.objects["event"]
    event.refresh_from_db()
    return {"schema": None, "expected_version": event.version}


RESUME_CREATE = "/api/v1/member/saved-details/resume-assets/"


def _resume_create_values(world, operation, serializer, bindings):
    """create_resume refuses a filename that is not a .pdf (invalid_pdf); the sampler's string is not one.
    The bytes themselves are only validated at complete, by the unrelaxed validate_pdf."""
    if operation.path != RESUME_CREATE:  # complete/delete sit under the same prefix
        return {}
    return {"filename": "d02-resume.pdf", "bytes": 128, "mime": "application/pdf"}


HOOKS = {SAVED: saved_detail_world, COMPLETE: requirement_world, OVERRIDE: requirement_world}
VALUES = {SAVED: _saved_values, ACTIVATE: _activate_values, COMPLETE: _requirement_values,
          OVERRIDE: _requirement_values, MENTOR: _mentor_values, REVERSE: _reverse_values, FORM: _form_values, RESUME_CREATE: _resume_create_values}

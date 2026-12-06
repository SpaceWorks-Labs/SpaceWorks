"""Cold-custody regressions through production boundaries, browser and native."""
from uuid import uuid4

import pytest

from apps.audit.models import AuditLog
from apps.encryption.models import MakerspaceEncryptionKey
from apps.events.models import EventCommandReceipt
from apps.events.submissions import asset_workflow, workflow
from apps.presence.guard import MemberPresenceRequired
from tests.events.test_submission_preparation_order_r15_cx11a import (
    submission_world, no_custody, block_preparation,
)
from tests.events.test_asset_commands_cx11a_a4 import upload_transport
from tests.events.route_support_cx11a_a4 import send
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def retained(space):
    return (domain_snapshot(), list(MakerspaceEncryptionKey.objects.filter(makerspace=space)
        .order_by("pk").values()), AuditLog.objects.count(), EventCommandReceipt.objects.count())


def upload(participant):
    return {"filename": "resume.pdf" if participant else "slides.pptx", "bytes": 128,
        "mime": "application/pdf" if participant else
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        **({} if participant else {"group": "deck"})}


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("target", ["outsider_team", "missing_team", "outsider_resume"])
@pytest.mark.parametrize("key", [None, "events", "events.hackathons"])
def test_upload_refusal_never_enters_key_preparation(submission_world, monkeypatch, native, target, key):
    space, event, owner, outsider, team, _, clients = submission_world
    participant = target == "outsider_resume"
    actor = owner if target == "missing_team" else outsider
    args = {"makerspace_id": space.pk, "pk": event.pk}
    if not participant:
        args["team_id"] = 2147483647 if target == "missing_team" else team.pk
    route = "events-programme-member-" + ("participant-resumes" if participant else "teams-assets-list")
    before = retained(space)
    calls = block_preparation(monkeypatch)
    switched = None
    for enabled in (True, False, True):
        if not enabled and key:
            switched = disable(space, key)
        elif enabled and switched:
            restore(space, *switched)
        no_custody(space)
        with no_writes(http=True):
            response = send(clients[actor.pk, native], route, args, upload(participant), operation=str(uuid4()))
        assert response_pair(response) == (404, "not_found")
        assert calls == []
        assert retained(space) == before
        no_custody(space)


def remove_only(space, key):
    """Do not remove dependents: prove each prerequisite independently."""
    original = list(space.enabled_modules)
    space.enabled_modules = [value for value in original if value != key]
    space.save(update_fields=["enabled_modules"])
    return original


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("key", ["membership", "member_accounts"])
@pytest.mark.parametrize("operation", ["save", "submit", "withdraw", "team_upload", "resume_upload"])
def test_prerequisite_refuses_before_custody_and_same_command_restores(
        submission_world, monkeypatch, native, key, operation):
    space, event, owner, _, team, project, clients = submission_world
    args = {"makerspace_id": space.pk, "pk": event.pk}
    data = {"operation_id": str(uuid4()), "expected_version": project.version}
    method = "post"
    if operation.endswith("upload"):
        participant = operation == "resume_upload"
        data = upload(participant)
        route = "events-programme-member-" + ("participant-resumes" if participant else "teams-assets-list")
        if not participant:
            args["team_id"] = team.pk
    else:
        args["team_id"] = team.pk
        route = "events-programme-member-teams-submission"
        if operation == "save":
            method = "patch"
            data["title"] = "Restored project"
        else:
            route += "-" + operation
        if operation == "submit":
            from apps.events.submissions.models_stages import SubmissionStage
            stage = SubmissionStage.objects.create(event=event, position=1, name="Presentation",
                content_mode="presentation", deadline=event.ends_at)
            data["stage_id"] = stage.pk
            project.ai_declaration = project.reuse_declaration = {"used": False, "details": ""}
            project.save(update_fields=["ai_declaration", "reuse_declaration"])
    operation_id = data.get("operation_id", str(uuid4()))
    original = remove_only(space, key)
    before = retained(space)
    with monkeypatch.context() as blocked:
        calls = block_preparation(blocked)
        no_custody(space)
        with no_writes(http=True):
            response = send(clients[owner.pk, native], route, args, data, method, operation=operation_id)
        assert response_pair(response) == (403, "membership_required")
        assert calls == []
        assert retained(space) == before
        no_custody(space)
    space.enabled_modules = original
    space.save(update_fields=["enabled_modules"])
    upload_transport(monkeypatch)
    result = send(clients[owner.pk, native], route, args, data, method, operation=operation_id)
    assert response_pair(result) == (201 if operation.endswith("upload") else 200, None)
    assert MakerspaceEncryptionKey.objects.filter(makerspace=space).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="encryption.dek_created").count() == 1
    no_custody(space)


@pytest.mark.parametrize("key", ["membership", "member_accounts"])
@pytest.mark.parametrize("operation", ["save", "team_upload", "resume_upload"])
def test_direct_command_prerequisites_precede_preparation(submission_world, monkeypatch, key, operation):
    space, event, owner, _, team, project, _ = submission_world
    operation_id = str(uuid4())

    def invoke():
        if operation == "save":
            return workflow.command(actor=owner, event_id=event.pk, team_id=team.pk, action="save",
                operation_id=operation_id, expected_version=project.version, data={"title": "Direct restore"})
        participant = operation == "resume_upload"
        data = upload(participant)
        data.update(group="resume" if participant else "deck", subtype="pdf" if participant else "auto")
        return asset_workflow.initialize_asset(actor=owner, event_id=event.pk,
            team_id=None if participant else team.pk, participant=participant, operation_id=operation_id, data=data)

    original = remove_only(space, key)
    before = retained(space)
    with monkeypatch.context() as blocked:
        calls = block_preparation(blocked)
        with no_writes(), pytest.raises(MemberPresenceRequired) as caught:
            invoke()
        assert caught.value.code == "membership_required"  # HTTP mapping is pinned above to exactly 403.
        assert calls == []
        assert retained(space) == before
        no_custody(space)
    space.enabled_modules = original
    space.save(update_fields=["enabled_modules"])
    result = invoke()
    assert result["version"] == (2 if operation == "save" else 1)
    assert MakerspaceEncryptionKey.objects.filter(makerspace=space).count() == 1
    no_custody(space)

"""Valid programme standing cannot prepare keys for another owner's addressed asset."""
from uuid import uuid4

import pytest
from django.test import override_settings

from apps.audit.models import AuditLog
from apps.encryption.models import MakerspaceEncryptionKey
from apps.events.submissions import api_assets, asset_workflow
from apps.events.submissions.errors import SubmissionError
from apps.events.submissions.models_assets import SubmissionAssetWork
from apps.events.submissions.models_projects import HackathonSubmission
from tests.events.programme.mentoring.helpers import led_team
from tests.events.route_support_cx11a_a4 import send
from tests.events.test_preparation_refusals_r16_cx11a import retained
from tests.events.test_submission_preparation_order_r15_cx11a import submission_world, block_preparation, no_custody
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]
P = "events-programme-member-"


def seed_asset(event, member, team, project, participant):
    identity = uuid4().hex
    owner = {"member": member} if participant else {"team": team, "submission": project}
    asset = asset_workflow.model_for(participant).objects.create(event=event, **owner,
        kind="resume" if participant else "deck", purpose="resume" if participant else "project",
        original_filename="resume.pdf" if participant else "slides.pptx", extension="pdf" if participant else "pptx",
        subtype="pdf" if participant else "auto", effective_cap=1024, declared_mime="application/pdf",
        declared_bytes=128, reserved_bytes=128, uploaded_by=member, state="uploading",
        staging_key="staging/" + identity, verification_key="verification/" + identity, object_key=identity)
    SubmissionAssetWork.objects.create(**{"participant_asset" if participant else "asset": asset})
    return asset


@pytest.mark.parametrize("entry,participant,operation", [
    (entry, participant, operation)
    for entry in ("browser", "native", "service") for participant in (False, True)
    for operation in ("detail", "complete", "abort", "delete", "resume", "parts")
    if entry == "service" or not (operation == "delete" and not participant
                                 or operation in {"resume", "parts"} and participant)
])
@pytest.mark.parametrize("missing", [False, True], ids=["other-owner", "missing-id"])
def test_addressed_assets_conceal_before_any_preparation(
        submission_world, monkeypatch, entry, participant, missing, operation):
    space, event, owner, peer, team, project, clients = submission_world
    with override_settings(PII_ENCRYPTION_ENABLED=False):
        peer_team = led_team(event, peer, "Other asset owners")
        peer_project = HackathonSubmission.objects.create(event=event, team=peer_team)
        foreign = seed_asset(event, peer, peer_team, peer_project, participant)
        owned = seed_asset(event, owner, team, project, participant)
    asset_id = 2147483647 if missing else foreign.pk
    args = {"makerspace_id": space.pk, "pk": event.pk, "asset_id": asset_id}
    if not participant:
        args["team_id"] = team.pk
    stem = P + ("participant-resume-" if participant else "teams-assets-")
    body = {"operation_id": str(uuid4()), "expected_version": 1, "generation": 1}
    if operation == "parts":
        body["part_numbers"] = [1]
    if operation == "delete":
        body.pop("generation")
    parameters = dict(actor=owner, event_id=event.pk, team_id=None if participant else team.pk,
                      asset_id=asset_id, participant=participant)

    def invoke():
        if entry != "service":
            route = stem + ("detail" if operation == "delete" else operation)
            return send(clients[owner.pk, entry == "native"], route, args, body,
                        "get" if operation == "detail" else "delete" if operation == "delete" else "post")
        if operation == "detail":
            return api_assets.owned_asset(**parameters)
        if operation in {"resume", "parts"}:
            return api_assets.resume_upload(**parameters, **body)
        return asset_workflow.asset_command(**parameters, **{**body, "generation": 1}, action=operation)

    before = retained(space)
    with monkeypatch.context() as blocked:
        calls = block_preparation(blocked)
        with no_writes(http=entry != "service"):
            if entry == "service":
                with pytest.raises(SubmissionError) as caught:
                    invoke()
                assert (caught.value.status_code, caught.value.code) == (404, "not_found")
            else:
                assert response_pair(invoke()) == (404, "not_found")
        assert calls == []
        assert retained(space) == before
        no_custody(space)
    # Same owner/programme path, with actual key preparation and locks, must still succeed.
    if entry == "service":
        result = api_assets.owned_asset(**{**parameters, "asset_id": owned.pk})
        assert (result.pk, result.state) == (owned.pk, "uploading")
    else:
        response = send(clients[owner.pk, entry == "native"], stem + "detail",
                        {**args, "asset_id": owned.pk}, method="get")
        assert response_pair(response) == (200, None)
        assert (response.data["asset_id"], response.data["state"]) == (owned.pk, "uploading")
    assert MakerspaceEncryptionKey.objects.filter(makerspace=space).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="encryption.dek_created").count() == 1
    no_custody(space)

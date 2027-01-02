"""Additional owner commands found by the full events-tree preparation search."""
import pytest
from django.http import Http404
from rest_framework.exceptions import APIException

from apps.events.hackathons.admission_transactions import command as admission
from apps.events.staged_forms.transactions import command as stage
from apps.hardware_requests.exceptions import workflow_exception_handler
from tests.events.route_helpers_cx11a_a2 import command
from tests.events.test_prize_member_preparation_cx11a import cold_world, no_custody
from tests.events.test_prize_owner_admission_r32_cx11a import block_prize_preparation, seed_key, snapshot
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("existing", [False, True], ids=["no-key", "cold-broker"])
@pytest.mark.parametrize("verb", ["application.date_review", "application.repair_consent", "application.withdraw",
    "teams.edit", "teams.invite", "teams.decline", "teams.lock", "teams.handover", "teams.remove", "teams.cancel",
    "teams.leave", "teams.comment", "teams.accept", "teams.request"])
@pytest.mark.parametrize("missing", [False, True])
def test_admission_owner_commands_refuse_before_shared_preparation_and_receipt_dml(
        cold_world, existing, verb, missing, monkeypatch):
    space, _, outsider, rows, _, _ = cold_world
    seed_key(space, existing)
    team_id = rows["snapshot"].submission.team_id + (999999 if missing or verb == "teams.request" else 0)
    action = verb + (":" + str(team_id) if verb.startswith("teams.") else "")
    before = snapshot(space)
    with monkeypatch.context() as blocked:
        calls = block_prize_preparation(blocked)
        with no_writes():
            with pytest.raises((Http404, APIException)) as caught:
                with admission(event_id=rows["event"].pk, actor=outsider,
                               data=command(token="absent-invitation"), action=action, owner=True):
                    pytest.fail("An unrelated account entered an owner transaction")
            assert response_pair(workflow_exception_handler(caught.value, {})) == (404, "not_found")
        assert calls == [] and snapshot(space) == before
    no_custody(space)


@pytest.mark.parametrize("existing", [False, True], ids=["no-key", "cold-broker"])
@pytest.mark.parametrize("verb", ["stage_response.submit", "stage_response.draft", "stage_file.create",
                                  "stage_file.complete", "stage_file.delete", "stage.draft"])
def test_staged_owner_commands_refuse_missing_addressed_subject_before_key_preparation(
        cold_world, existing, verb, monkeypatch):
    space, owner, _, rows, _, _ = cold_world
    seed_key(space, existing)
    before = snapshot(space)
    with monkeypatch.context() as blocked:
        calls = block_prize_preparation(blocked)
        with no_writes():
            with pytest.raises(APIException) as caught:
                with stage(event_id=rows["event"].pk, actor=owner, data=command(),
                           action=verb + ":999999", owner=True, virtual=True):
                    pytest.fail("A missing subject entered an owner transaction")
            assert response_pair(workflow_exception_handler(caught.value, {})) == (404, "not_found")
        assert calls == [] and snapshot(space) == before
    no_custody(space)

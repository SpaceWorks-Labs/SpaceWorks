"""EVT-GAP-D: the staff team-mapping import (preview then commit) on a live and on a closed event.

Contract asserted from `mentoring/import_workflow.py`: preview takes version 0 and answers 201 with a 15 minute token
and the SHA of the validated mapping; commit needs that token and SHA, stamps `committed_at`, and a second commit of the
same preview is 409 `already_committed`; a wrong SHA is 409 `mapping_changed`. Nothing here reads `Event.status`.
"""
from uuid import uuid4

import pytest

from tests.events.route_helpers_cx11a_a2 import command, model, send
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("status", ["published", "cancelled", "completed"])
def test_team_import_previews_then_commits_once_on_a_live_and_a_closed_event(status):
    space, client, _foreign, rows = world(False)
    event, team, actor = rows["event"], rows["team"], rows["role"].member
    event.status = status
    event.save(update_fields=["status"])
    kwargs = {"pk": event.pk}
    mapping = [{"team_id": team.pk, "member_ids": [rows["membership"].user_id], "alias": "EVTGD bench"}]
    preview = send(client, "admin-teams-import-preview", kwargs, command(0, rows=mapping))
    assert response_pair(preview) == (201, None), preview.data
    assert (preview.data["state"], preview.data["mapping_count"]) == ("preview", 1)
    token, sha = preview.data["preview_token"], preview.data["mapping_sha256"]
    wrong = send(client, "admin-teams-import-commit", kwargs,
                 command(preview.data["version"], preview_token=token, mapping_sha256="0" * 64))
    assert response_pair(wrong) == (409, "mapping_changed"), wrong.data
    body = command(preview.data["version"], preview_token=token, mapping_sha256=sha)
    committed = send(client, "admin-teams-import-commit", kwargs, body)
    assert response_pair(committed) == (200, None), committed.data
    assert committed.data["state"] == "committed"
    again = send(client, "admin-teams-import-commit", kwargs,
                 {**body, "operation_id": str(uuid4()), "expected_version": committed.data["version"]})
    assert response_pair(again) == (409, "already_committed"), again.data
    assert model("MentorImportPreview").objects.get(token=token).committed_at is not None

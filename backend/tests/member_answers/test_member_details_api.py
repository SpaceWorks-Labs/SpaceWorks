"""`GET/PUT /member/makerspaces/<id>/details`: own membership only, switch-gated, audited by keys only."""
import json

import pytest
from django.contrib.auth import get_user_model

from apps.audit.models import AuditLog
from apps.member_answers import store
from apps.member_answers.models import MemberAnswer
from tests.accounts.account_factories import make_staff
from tests.member_answers.helpers import (
    CRAFT, WHY, add_member, admit_with_snapshot, details_url, drop_feature, make_world, set_form,
)
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db]


def test_get_lists_what_is_missing_the_form_and_the_prefill():
    space, _, user, _ = make_world("mad-get")
    response = authenticated_client(user).get(details_url(space))
    assert response.status_code == 200, response.content
    assert response.data["complete"] is False
    assert [m["id"] for m in response.data["missing"]] == ["why"]
    assert response.data["application_schema"][0]["id"] == "why" and response.data["answers"] == {}
    assert response.data["blocking"] is True  # every live switch is on in this world, including the gate


def test_put_stores_the_answers_and_the_audit_row_holds_keys_never_values():
    space, _, user, membership = make_world("mad-put")
    client = authenticated_client(user)
    response = client.put(details_url(space), {"answers": {"why": "sensitive-sentence"}}, format="json")
    assert response.status_code == 200, response.content
    assert response.data["complete"] is True and response.data["blocking"] is False
    assert response.data["answers"] == {"why": "sensitive-sentence"}
    row = MemberAnswer.objects.get(membership=membership)
    assert (row.question_key, row.source) == ("why", "member")
    entry = AuditLog.objects.get(action="membership.answers_changed", actor=user)
    assert entry.meta["changed_keys"] == ["why"] and entry.meta["via"] == "member_details"
    assert "sensitive-sentence" not in json.dumps(entry.meta)
    assert client.get(details_url(space)).data["complete"] is True


def test_put_runs_the_join_forms_own_validation():
    space, manager, user, _ = make_world("mad-validate")
    set_form(space, manager, [WHY, CRAFT])
    client = authenticated_client(user)
    refused = client.put(details_url(space), {"answers": {"why": "x"}}, format="json")
    assert refused.status_code == 400 and "craft" in json.dumps(refused.data)
    unknown = client.put(details_url(space), {"answers": {"why": "x", "craft": "y", "extra": "z"}}, format="json")
    assert unknown.status_code == 400
    assert client.put(details_url(space), {}, format="json").status_code == 400
    assert MemberAnswer.objects.count() == 0 and not AuditLog.objects.filter(action="membership.answers_changed")


def test_a_space_with_no_form_has_nothing_to_complete():
    space, manager, user, _ = make_world("mad-noform")
    set_form(space, manager, None)
    client = authenticated_client(user)
    assert client.get(details_url(space)).data["complete"] is True
    assert client.put(details_url(space), {"answers": {}}, format="json").status_code == 400


def test_the_gate_switch_alone_controls_blocking():
    space, _, user, _ = make_world("mad-gate")
    drop_feature(space, "membership.details_gate_access")
    response = authenticated_client(user).get(details_url(space))
    assert response.data["complete"] is False and response.data["blocking"] is False


def test_switch_off_is_404_for_read_and_write():
    space, _, user, _ = make_world("mad-off")
    drop_feature(space, "membership.member_answers", "membership.details_gate_access")
    client = authenticated_client(user)
    assert client.get(details_url(space)).status_code == 404
    assert client.put(details_url(space), {"answers": {"why": "x"}}, format="json").status_code == 404
    assert MemberAnswer.objects.count() == 0


def test_a_person_without_a_membership_here_gets_404_and_cannot_touch_another_member():
    space, _, user, membership = make_world("mad-scope")
    other_space = live_space("mad-scope-else", MODULE_KEYS)
    stranger = authenticated_client(add_member(other_space, "mad-stranger")[0])
    assert stranger.get(details_url(space)).status_code == 404
    assert stranger.put(details_url(space), {"answers": {"why": "x"}}, format="json").status_code == 404
    colleague, colleague_row = add_member(space, "mad-colleague")
    authenticated_client(colleague).put(details_url(space), {"answers": {"why": "mine"}}, format="json")
    assert MemberAnswer.objects.filter(membership=membership).count() == 0  # one member's PUT never reaches another's
    assert MemberAnswer.objects.get(membership=colleague_row).makerspace_id == space.pk


def test_staff_without_a_member_membership_is_refused_and_anonymous_is_unauthorised():
    from rest_framework.test import APIClient
    space, _, _, _ = make_world("mad-staff")
    staff = make_staff(space, username="mad-staff-only", role_slug="inventory_manager")
    assert authenticated_client(staff).get(details_url(space)).status_code in (403, 404)
    assert APIClient().get(details_url(space)).status_code in (401, 403)


def test_a_suspended_member_cannot_use_it():
    space, _, user, _ = make_world("mad-suspended")
    get_user_model().objects.filter(pk=user.pk).update(access_status="suspended")
    reloaded = get_user_model().objects.get(pk=user.pk)
    assert authenticated_client(reloaded).get(details_url(space)).status_code in (401, 403, 404)


OPTIONAL_NOTE = {"id": "note", "label": "Dietary note", "type": "short_text", "required": False, "options": []}


@pytest.mark.parametrize("from_application", [False, True])
def test_blanking_an_optional_answer_withdraws_it(from_application):
    """backend-B25 F4: a null is stored, so the admitting application's older value does not come back."""
    space, _, user, membership = make_world(f"mad-clear-{int(from_application)}", [WHY, OPTIONAL_NOTE])
    client = authenticated_client(user)
    if from_application:
        admit_with_snapshot(space, user, {"note": ("short_text", "peanuts")})
    else:
        assert client.put(details_url(space), {"answers": {"why": "x", "note": "peanuts"}}, format="json").status_code == 200
    assert client.get(details_url(space)).data["answers"]["note"] == "peanuts"

    response = client.put(details_url(space), {"answers": {"why": "x"}}, format="json")

    assert response.status_code == 200, response.content
    assert "note" not in response.data["answers"] and "note" not in client.get(details_url(space)).data["answers"]
    assert "note" not in store.stored_answers(membership)
    assert store.batch_stored_answers(space, {membership: {"note"}})[membership.pk] == {}
    assert "note" in AuditLog.objects.filter(action="membership.answers_changed").latest("pk").meta["changed_keys"]

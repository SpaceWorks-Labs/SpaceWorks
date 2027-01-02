"""Durable answers (decision 7) and completeness against the CURRENT form (decision 10)."""
import json

import pytest

from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership, MembershipRequest
from apps.member_answers import completeness, hooks, requirements, services, store
from apps.member_answers.models import MemberAnswer
from tests.encryption.conftest import enabled_encryption
from tests.member_answers.helpers import (
    CRAFT, V2, WHY, add_member, admit_with_snapshot, drop_feature, make_world, set_form,
)

pytestmark = [pytest.mark.django_db]


def fresh(membership):
    return MakerspaceMembership.objects.select_related("makerspace").get(pk=membership.pk)


def test_a_new_required_question_marks_a_member_incomplete_and_answering_clears_it():
    space, manager, user, membership = make_world("ma-new-q")
    status = completeness.member_status(membership)
    assert status["complete"] is False and [m["id"] for m in status["missing"]] == ["why"]
    done = services.save_details(user, membership, {"why": "I make things"})
    assert done["complete"] is True and done["answers"] == {"why": "I make things"}
    set_form(space, manager, [WHY, CRAFT])  # the space adds a question later: everyone is incomplete again
    again = completeness.member_status(fresh(membership))
    assert [m["id"] for m in again["missing"]] == ["craft"]


def test_relaxing_or_removing_a_question_clears_the_member_without_a_migration():
    space, manager, _, membership = make_world("ma-relax")
    assert completeness.is_complete(membership) is False
    set_form(space, manager, [{**WHY, "required": False}])
    assert completeness.is_complete(fresh(membership)) is True
    set_form(space, manager, [WHY])
    assert completeness.is_complete(fresh(membership)) is False
    set_form(space, manager, None)
    assert completeness.is_complete(fresh(membership)) is True


def test_answers_in_the_admitting_application_count_before_any_durable_row_exists():
    space, _, user, membership = make_world("ma-snapshot")
    admit_with_snapshot(space, user, {"why": ("paragraph", "from the application")})
    assert MemberAnswer.objects.count() == 0
    assert completeness.is_complete(membership) is True
    assert store.stored_answers(membership) == {"why": "from the application"}


def test_a_durable_answer_wins_over_the_older_application_snapshot():
    space, _, user, membership = make_world("ma-wins")
    admit_with_snapshot(space, user, {"why": ("paragraph", "old")})
    services.save_details(user, membership, {"why": "new"})
    assert store.stored_answers(membership)["why"] == "new"


def test_activation_hook_copies_the_application_and_audits_keys_only():
    space, _, user, membership = make_world("ma-hook")
    admit_with_snapshot(space, user, {"why": ("paragraph", "secret-pineapple")})
    assert hooks.on_membership_activated(membership) == ["why"]
    row = MemberAnswer.objects.get(membership=membership)
    assert (row.question_key, row.source, json.loads(row.value)) == ("why", "request", "secret-pineapple")
    assert row.source_request_id is not None
    entry = AuditLog.objects.get(action="membership.answers_changed", target_id=str(membership.pk))
    assert entry.meta["changed_keys"] == ["why"] and entry.meta["via"] == "request"
    assert "secret-pineapple" not in json.dumps(entry.meta)
    assert hooks.on_membership_activated(membership) == []  # idempotent: nothing changed, nothing written
    assert AuditLog.objects.filter(action="membership.answers_changed").count() == 1


def test_form_completed_hook_is_a_noop_until_the_membership_exists():
    space, _, user, _ = make_world("ma-completed")
    request = admit_with_snapshot(space, user, {"why": ("paragraph", "x")})
    assert hooks.on_form_completed(request) == ["why"]
    stranger = MembershipRequest(makerspace=space, user=None, application_answers=request.application_answers)
    assert hooks.on_form_completed(stranger) == []


def test_a_conditional_required_question_counts_only_while_its_condition_holds():
    space, _, user, membership = make_world("ma-cond", schema=V2)
    assert [m["id"] for m in completeness.member_status(membership)["missing"]] == ["craft"]
    services.save_details(user, membership, {"craft": "clay"})
    assert completeness.is_complete(membership) is True  # level unanswered: pro_note is not shown
    store.record_answers(user, membership, {"level": {"option_id": "pro"}}, source="member")
    assert [m["id"] for m in completeness.member_status(membership)["missing"]] == ["pro_note"]
    assert completeness.incomplete_ids(space, [membership]) == {membership.pk}
    services.save_details(user, membership, {"craft": "clay", "level": {"option_id": "pro"}, "pro_note": "ten years"})
    assert completeness.is_complete(membership) is True


def test_file_and_derived_questions_are_never_required_of_the_member():
    gated = {"questions": [{"id": "doc", "type": "file", "label": "ID", "required": True}]}
    assert requirements.missing_questions(gated, {}) == []
    assert requirements.details_schema(gated)["questions"][0]["required"] is False
    plain = {"questions": [{"id": "craft", "type": "short_text", "label": "Craft", "required": True}]}
    assert [q["id"] for q in requirements.missing_questions(plain, {})] == ["craft"]
    assert requirements.missing_questions(plain, {"craft": "  "}) != []  # blank is unanswered


def test_the_switch_off_makes_everything_inert_and_keeps_stored_answers():
    space, _, user, membership = make_world("ma-off")
    services.save_details(user, membership, {"why": "kept"})
    drop_feature(space, "membership.member_answers", "membership.details_gate_access")
    membership = fresh(membership)
    assert completeness.incomplete_ids(space, [membership]) == set()
    assert completeness.member_status(membership)["schema"] is None
    request = admit_with_snapshot(space, user, {"why": ("paragraph", "y")})
    assert store.record_from_request(membership, request, source="request") == []
    assert MemberAnswer.objects.filter(membership=membership).count() == 1


def test_bulk_completeness_reports_exactly_the_members_missing_a_required_answer():
    space, _, user, membership = make_world("ma-bulk")
    _, other = add_member(space, "ma-bulk-other")
    services.save_details(user, membership, {"why": "done"})
    assert completeness.incomplete_ids(space, [membership, other]) == {other.pk}
    assert completeness.incomplete_ids(space, []) == set()


def test_bulk_completeness_refuses_more_members_than_one_bounded_pass_may_read(monkeypatch):
    space, _, _, membership = make_world("ma-cap")
    monkeypatch.setattr(completeness, "MAX_CANDIDATES", 0)
    with pytest.raises(completeness.TooManyMembers):
        completeness.incomplete_ids(space, [membership])


def test_the_answer_value_is_ciphertext_at_rest_and_the_registry_knows_the_field():
    from apps.encryption.crypto import is_envelope
    from apps.encryption.registry import fields_for_label
    assert [f.field_name for f in fields_for_label("member_answers.MemberAnswer")] == ["value"]
    space, _, user, membership = make_world("ma-crypt")
    with enabled_encryption():
        services.save_details(user, membership, {"why": "top-secret-text"})
        raw = MemberAnswer.objects.filter(membership=membership).values_list("value", flat=True).get()
        assert is_envelope(raw) and "top-secret-text" not in raw
        assert store.durable_answers(membership) == {"why": "top-secret-text"}


def test_a_staff_only_answer_is_never_shown_back_to_the_member():
    schema = {"schema_version": 2, "form_id": "join", "revision": 1, "questions": [
        {"id": "craft", "type": "short_text", "label": "Craft", "required": True},
        {"id": "staff_note", "type": "short_text", "label": "Internal note", "required": False, "visibility": "server"}]}
    space, _, user, membership = make_world("ma-staffonly", schema=schema)
    admit_with_snapshot(space, user, {"craft": ("short_text", "clay"), "staff_note": ("short_text", "watch this one")})
    status = completeness.member_status(membership)
    assert status["complete"] is True and status["answers"] == {"craft": "clay"}
    assert [q["id"] for q in status["schema"]["questions"]] == ["craft"]

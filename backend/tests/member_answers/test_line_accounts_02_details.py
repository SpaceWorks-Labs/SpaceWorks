from unittest.mock import Mock

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.constants import PRIVATE_NO_STORE
from apps.makerspaces.models import MakerspaceMembership
from apps.member_answers import completeness, hooks, predicates, reminders, services, store, views
from apps.member_answers.models import MemberDetailsReminder
from tests.member_answers.helpers import WHY, add_member, details_url, drop_feature, make_world
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("empty", [None, "", [], {"option_ids": []}])
def test_bulk_completeness_matches_member_view_for_empty_durable_values(empty):
    space, _, user, member = make_world("empty-durable")
    store.record_answers(user, member, {"why": empty}, source="member")

    assert completeness.member_status(member)["complete"] is False
    assert completeness.incomplete_ids(space, [member]) == {member.pk}


def test_bulk_candidate_limit_does_not_read_the_rest_of_an_iterator(monkeypatch):
    space, _, _, member = make_world("bounded-members")
    monkeypatch.setattr(completeness, "MAX_CANDIDATES", 1)

    def candidates():
        yield member
        yield member
        pytest.fail("The candidate cap has already been reached")

    with pytest.raises(completeness.TooManyMembers):
        completeness.incomplete_ids(space, candidates())


def test_bulk_completeness_uses_the_same_query_count_for_more_members():
    space, _, _, first = make_world("details-query-count")
    additional = [add_member(space, f"details-query-member-{i}")[1] for i in range(5)]
    with CaptureQueriesContext(connection) as group_one:
        assert completeness.incomplete_ids(space, [first]) == {first.pk}
    with CaptureQueriesContext(connection) as group_many:
        assert completeness.incomplete_ids(space, [first, *additional]) == {first.pk, *(m.pk for m in additional)}
    assert len(group_many) == len(group_one)


def test_save_details_accepts_text_when_the_join_form_also_requires_a_file():
    schema = {
        "schema_version": 2, "form_id": "join", "revision": 1,
        "questions": [
            {**WHY, "type": "short_text"},
            {"id": "attachment", "type": "file", "label": "Attachment", "required": True,
             "sensitive": True,
             "file": {"purpose": "application_form_file", "max_files": 1, "max_bytes_each": 1000}},
        ],
    }
    space, _, user, member = make_world("details-with-file", schema)
    response = authenticated_client(user).put(
        details_url(space), {"answers": {"why": "I make things"}}, format="json",
    )
    assert response.status_code == 200, response.data
    assert response.data["complete"] is True
    assert response.data["answers"] == {"why": "I make things"}
    assert response["Cache-Control"] == PRIVATE_NO_STORE
    assert store.durable_answers(member) == {"why": "I make things"}


@pytest.mark.allow_unadmitted_write(reason="The test itself revokes the membership inside the request.")
def test_details_put_refuses_a_membership_revoked_after_the_initial_read(monkeypatch):
    space, _, user, member = make_world("details-revoked")
    save = services.save_details

    def after_revocation(*args):
        MakerspaceMembership.objects.filter(pk=member.pk).update(status="revoked")
        return save(*args)

    monkeypatch.setattr(views.services, "save_details", after_revocation)
    response = authenticated_client(user).put(details_url(space), {"answers": {"why": "new"}}, format="json")
    assert (response.status_code, response.data["code"]) == (404, "not_found")
    assert store.durable_answers(member) == {}


def test_member_details_write_locks_parent_before_first_insert(monkeypatch):
    _, _, user, member = make_world("details-lock-parent")
    lock = Mock(wraps=MakerspaceMembership.objects.select_for_update)
    monkeypatch.setattr(MakerspaceMembership.objects, "select_for_update", lock)
    assert store.record_answers(user, member, {"why": "first"}, source="member") == ["why"]
    lock.assert_called_once_with(no_key=True)


def test_switch_off_complete_predicate_does_not_enumerate_members(monkeypatch):
    space, _, _, member = make_world("details-predicate-off")
    drop_feature(space, "membership.member_answers", "membership.details_gate_access")
    monkeypatch.setattr(completeness, "MAX_CANDIDATES", 0)
    base = MakerspaceMembership.objects.filter(pk=member.pk)
    now = timezone.now()

    complete = predicates._compile({"op": "complete"}, space, base, now, {})
    incomplete = predicates._compile({"op": "incomplete"}, space, base, now, {})
    assert list(base.filter(complete)) == [member]
    assert not base.filter(incomplete).exists()


def test_copy_stays_best_effort_when_the_failure_audit_also_fails(monkeypatch):
    _, _, _, membership = make_world("details-copy-fallback")
    monkeypatch.setattr(store, "record_from_request", Mock(side_effect=RuntimeError("copy unavailable")))
    monkeypatch.setattr(hooks, "record", Mock(side_effect=RuntimeError("audit unavailable")))
    assert hooks.copy_request_answers(membership, None, source="renewal") == []


def test_reminder_sweep_processes_each_batch_and_only_clears_complete_members(monkeypatch):
    space, _, user, complete = make_world("details-reminder-batch")
    _, incomplete = add_member(space, "reminder-next-batch")
    store.record_answers(user, complete, {"why": "Done"}, source="member")
    MemberDetailsReminder.objects.create(makerspace=space, membership=complete)
    retained = MemberDetailsReminder.objects.create(makerspace=space, membership=incomplete)
    monkeypatch.setattr(reminders, "CHUNK", 1)
    claim = Mock(return_value=retained)
    monkeypatch.setattr(reminders, "claim_round", claim)
    now = timezone.now()

    assert reminders.remind_space(space, now) == 1
    claim.assert_called_once_with(space, incomplete, now)
    assert list(MemberDetailsReminder.objects.filter(makerspace=space)) == [retained]

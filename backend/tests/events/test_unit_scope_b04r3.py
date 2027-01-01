"""B04-r3 F3 (decision 2196): the certificate count and three narrowed surfaces stay inside the actor's unit."""
from unittest.mock import create_autospec
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from rest_framework.exceptions import NotFound

from apps.events import event_authority, services_capabilities, unit_scope
from apps.events.certificates import batches, views
from apps.events.judging import peoples_choice_ballots, progress

IN_UNIT, OUTSIDE = 1, 2
EVENT = SimpleNamespace(pk=7, makerspace_id=3, makerspace=None, version=1)
SUBJECTS = [{"subject_kind": "registration", "subject_id": OUTSIDE, "kind": "attendance"}]


@pytest.fixture(autouse=True)
def limited_actor(monkeypatch):
    monkeypatch.setattr(unit_scope, "allowed_ids", lambda *args: {IN_UNIT})
    monkeypatch.setattr(event_authority, "get_event", lambda *args, **_more: EVENT)
    monkeypatch.setattr(event_authority, "require", lambda *args: None)


def test_the_eligible_count_is_the_unit_s(monkeypatch):
    rows = Mock(return_value=SimpleNamespace(count=lambda: 1))
    monkeypatch.setattr(batches, "attended_rows", rows)
    answer = views.CertificateEligibilityView().get(SimpleNamespace(user=object()), pk=EVENT.pk)
    assert answer.data["eligible_count"] == 1
    rows.assert_called_once_with(EVENT.pk, {IN_UNIT})


def _issuance(monkeypatch):
    prepared = SimpleNamespace(account_ids=(), revalidate=None,
                               recipient=lambda kind, pk: SimpleNamespace(member_id=pk))
    monkeypatch.setattr(services_capabilities, "admit_capabilities", create_autospec(services_capabilities.admit_capabilities, return_value=None))
    monkeypatch.setattr(batches, "prepare_issuance", lambda *args, **kwargs: prepared)
    monkeypatch.setattr(batches, "event_command", lambda *args, **kwargs: nullcontext((EVENT, object())))
    monkeypatch.setattr(batches, "require_subject", lambda *args, **kwargs: None)
    monkeypatch.setattr(batches, "require_version", lambda *args: None)
    monkeypatch.setattr(batches, "CertificateIssueBatch", SimpleNamespace(
        objects=SimpleNamespace(filter=lambda **kwargs: SimpleNamespace(first=lambda: None),
                                create=Mock(side_effect=AssertionError("a batch was created")))))


def test_preview_of_a_subject_outside_the_unit_is_missing(monkeypatch):
    _issuance(monkeypatch)
    with pytest.raises(NotFound):
        batches.preview(EVENT, actor=object(), subjects=SUBJECTS)


def test_enqueue_of_a_subject_outside_the_unit_is_missing(monkeypatch):
    _issuance(monkeypatch)
    with pytest.raises(NotFound):
        batches.enqueue(EVENT.pk, actor=object(), operation_id="one", expected_version=1,
                        subjects=SUBJECTS, publish_event_details=False)


def test_voiding_a_voter_outside_the_unit_is_missing(monkeypatch):
    def require_in_unit(actor, makerspace_id, user_id, action):
        if user_id != IN_UNIT:
            raise NotFound()

    monkeypatch.setattr(unit_scope, "require_user_in_scope", require_in_unit)
    vote = SimpleNamespace(voter_id=OUTSIDE)
    locked = SimpleNamespace(filter=lambda **kwargs: SimpleNamespace(first=lambda: vote))
    monkeypatch.setattr(peoples_choice_ballots, "PeoplesChoiceVote",
                        SimpleNamespace(objects=SimpleNamespace(select_for_update=lambda: locked)))
    monkeypatch.setattr(peoples_choice_ballots, "mutation", lambda *args, **kwargs: nullcontext((EVENT, None)))
    monkeypatch.setattr(peoples_choice_ballots, "require_capability", lambda *args: None)
    monkeypatch.setattr(peoples_choice_ballots, "result_for", lambda event: None)
    monkeypatch.setattr(peoples_choice_ballots, "command", lambda *args, run, **kwargs: run())
    monkeypatch.setattr(peoples_choice_ballots, "require_version",
                        Mock(side_effect=AssertionError("another unit's vote was reached")))
    with pytest.raises(NotFound):
        peoples_choice_ballots.void(EVENT.pk, "handle", actor=object(),
                                    data={"expected_version": 1, "operation_id": "8f14e45f-ceea-467f-a1f9-6b8c2d3e4a5b", "reason": "Duplicate"})


def test_the_progress_report_does_not_name_a_judge_outside_the_unit(monkeypatch):
    from apps.accounts import pii_presentation
    from apps.accounts.models import User

    rows = SimpleNamespace(order_by=lambda *args: SimpleNamespace(values_list=lambda *a, **k: []))
    assignment = SimpleNamespace(judge_role_assignment_id=5, state="assigned")
    live = SimpleNamespace(pk=4, state="open", mode="ranked", min_reviews=1, configuration={}, projects=rows,
                           assignments=SimpleNamespace(select_related=lambda *a: SimpleNamespace(
                               order_by=lambda *b: [assignment])))
    monkeypatch.setattr(progress, "JudgingRound", SimpleNamespace(
        objects=SimpleNamespace(filter=lambda **kwargs: SimpleNamespace(first=lambda: live))))
    monkeypatch.setattr(progress, "runtime", lambda: SimpleNamespace(
        require_programme=lambda event: None, judge=lambda pk: SimpleNamespace(member_id=OUTSIDE)))
    monkeypatch.setattr(progress, "round_calculation", lambda round: {"rows": []})
    monkeypatch.setattr(pii_presentation, "pii_visible", lambda *args, **_more: True)
    person = SimpleNamespace(pk=OUTSIDE, display_name="Named Judge", username="judge")
    monkeypatch.setattr(User, "objects", SimpleNamespace(
        filter=lambda pk__in: SimpleNamespace(only=lambda *a: [person] if OUTSIDE in pk__in else [])))
    report = progress.report(EVENT.pk, live.pk, actor=object())
    assert [row["name"] for row in report["judges"]] == [""]

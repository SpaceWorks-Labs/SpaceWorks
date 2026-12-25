"""backend-B21 r3 F3: nothing about a person is left out of their file in silence."""
from datetime import datetime, timezone

import pytest
from django.apps import apps

from apps.accounts.models import User
from apps.data_export import subject_left_out as left_out
from apps.data_export.datasets import DATASETS
from apps.data_export.subject_archive import ACCOUNT_DATES, project_subject_row
from apps.data_export.subject_not_copied import NOT_COPIED
from apps.data_export.subject_person_paths import OWN_ROWS
from apps.data_export.subject_private_columns import hidden_columns
from apps.data_export.types import Fidelity
from apps.notifications.models_inbox import NotificationInboxRow

ME = 7
INBOX = "notifications.NotificationInboxRow"


def _undecided(label):
    return [line for line in left_out.problems() if line.startswith(label)]


@pytest.mark.parametrize(("label", "column"), [
    ("events.ApplicationReview", "assignment"), ("events.HackathonSubmission", "current_snapshot"),
    ("axes.AccessLog", "username")])
def test_the_guard_looks_behind_a_listed_model_and_at_sign_in_names(monkeypatch, label, column):
    assert _undecided(label) == []
    monkeypatch.setattr(left_out, "NOT_FOLLOWED",
                        {link: why for link, why in left_out.NOT_FOLLOWED.items() if link[0] != label})
    assert len(_undecided(label)) == 1 and column in _undecided(label)[0]


def test_sign_in_attempts_scores_and_reasons_say_what_they_are():
    """backend-B21 r4 F3: the reason is true for the row it stands for."""
    why = left_out.NOT_FOLLOWED
    for label, column in (("axes.AccessLog", "username"), ("axes.AccessAttempt", "username"),
                          ("axes.AccessFailureLog", "username"), ("axes.AccessAttemptExpiration", "access_attempt")):
        assert "another person's attempt" in why[label, column] and "act as you" not in why[label, column]
    assert "yours included" in why["events.JudgeScore", "assignment"] and "event page" in why["events.JudgeScore", "assignment"]
    for link in (("events.EventAward", "reason"), ("events.GalleryEntry", "hidden_reason")):
        assert "note by judges or the event team" in why[link]
    assert "Shared by several people" in why["events.EventAward", "submission_snapshot"]


def test_a_new_column_on_an_own_row_is_reported(monkeypatch):
    # The shape of a new column: on the model, neither copied nor named.
    spec = OWN_ROWS["integrations.EmailLog"]
    monkeypatch.setitem(OWN_ROWS, "integrations.EmailLog", spec._replace(
        fields=tuple(name for name in spec.fields if name != "bounced_at")))
    assert _undecided("integrations.EmailLog") == [
        "integrations.EmailLog.bounced_at: not copied. Copy it or say why in subject_not_copied"]


def test_every_named_column_exists():
    for label, groups in NOT_COPIED.items():
        names = " ".join(groups.values()).split()
        columns = {field.name for field in apps.get_model(label)._meta.concrete_fields}
        # A refund's sending times arrive with their own change; the list may be ahead of the table.
        assert set(names) - columns <= {"first_sent_at", "last_sent_at", "not_found_at"}, label
        assert len(names) == len(set(names)), label


def test_the_file_names_the_text_of_mails_and_the_reviews():
    report = left_out.left_out_report()
    mail = [row for row in report["fields"] if row["kind"] == "integrations.EmailLog" and "text_body" in row["fields"]]
    assert mail and {"subject", "html_body"} <= set(mail[0]["fields"]) and "e-mail" in mail[0]["why"]
    kinds = {kind for row in report["records"] for kind in row["kinds"]}
    assert {"events.ApplicationReview", "events.AdmissionStageReview", "events.HackathonSubmission",
            "axes.AccessLog", "axes.AccessAttempt"} <= kinds


def test_the_account_dates_and_choices_are_copied():
    dataset = next(d for d in DATASETS.values() if d.model == "accounts.User" and d.fidelity is Fidelity.PORTABLE)
    when = datetime(2026, 1, 2, tzinfo=timezone.utc)
    user = User(pk=ME, username="me", last_login=when, email_verified_at=when, optional_notice_events={"x": False},
                telegram_user_id="55")
    data = project_subject_row(dataset, user, ME)
    assert set(ACCOUNT_DATES) <= set(data)
    assert data["last_login"] == when and data["telegram_user_id"] == "55" and data["optional_notice_events"] == {"x": False}
    assert not {"password", "deletion_username"} & set(data)


@pytest.mark.parametrize(("values", "copied"), [
    ({"audience": "member", "written_for": "recipient", "feature": "events"}, True),
    ({"audience": "member", "written_for": "staff", "feature": "events"}, False),
    ({"audience": "member", "feature": "events"}, False),  # an older row that may be a door helper's notice
    ({"audience": "member", "feature": "members"}, True), ({"audience": "staff", "feature": "members"}, False)])
def test_own_notices_are_copied_with_their_text_and_staff_notices_without(values, copied):
    row = NotificationInboxRow(pk=1, user_id=ME, makerspace_id=4, title="Bea signed up", summary="Bea", **values)
    hidden = hidden_columns(INBOX, row, {ME})
    assert {"title", "summary"} <= set(OWN_ROWS[INBOX].fields) and ({"title", "summary"} & hidden == set()) is copied

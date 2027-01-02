"""An invite is claimed under the lock and mailed after it; an unanswered attempt is never repeated unasked."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from apps.id_programmes import invites
from apps.integrations import mail_retry_policy, tasks
from apps.space_controls.errors import SpaceSuspended


def _log(status="pending", source_kind=invites.SOURCE_KIND, **metadata):
    return SimpleNamespace(pk=5, status=status, source_kind=source_kind, source_metadata=metadata, error="",
                           refresh_from_db=lambda: None)


@pytest.mark.parametrize("log,outcome", [
    (_log("sent"), "sent"), (_log("pending"), "sent"), (_log("skipped"), "skipped"), (_log("sending"), "unconfirmed"),
    (_log("failed", acceptance="unknown"), "unconfirmed"),
    (_log("failed", acceptance="definite_nonacceptance"), "failed"), (_log("failed"), "failed"),
])
def test_the_outcome_says_only_what_the_mail_row_proves(log, outcome):
    assert invites._outcome(log) == outcome


def test_the_mail_leaves_after_the_claim_is_over(monkeypatch):
    steps, log = [], _log()

    def claim(*_ids):
        steps.append("claimed")
        return log

    monkeypatch.setattr(invites, "_claim_invite", claim)
    monkeypatch.setattr(tasks, "_claim_log", lambda pk: log)

    def deliver(row):
        steps.append("sent")
        row.status = "sent"

    monkeypatch.setattr("apps.integrations.dispatch._deliver", deliver)
    assert invites._send_invite(1, 7, 3) == "sent"
    assert steps == ["claimed", "sent"]


def test_a_delivery_that_breaks_off_is_not_confirmed(monkeypatch):
    log = _log("sending")
    monkeypatch.setattr(tasks, "_claim_log", lambda pk: log)

    def broken(row):
        raise RuntimeError("worker stopped")

    monkeypatch.setattr("apps.integrations.dispatch._deliver", broken)
    assert invites._deliver_invite(log) == "unconfirmed"


def test_a_pause_stops_the_job_instead_of_counting_the_card_as_done(monkeypatch):
    def paused(*_ids):
        raise SpaceSuspended()

    programme = SimpleNamespace(makerspace=SimpleNamespace(pk=1))
    rows = SimpleNamespace(filter=lambda **_kw: SimpleNamespace(first=lambda: programme))
    monkeypatch.setattr(invites.IdProgramme, "objects", SimpleNamespace(select_related=lambda *_a: rows))
    monkeypatch.setattr("apps.integrations.notification_cutover.sending_allowed", lambda: True)
    monkeypatch.setattr(invites, "_send_invite", paused)
    with pytest.raises(SpaceSuspended):
        invites.send_invites(1, 7, [3])


@pytest.mark.parametrize("log,only_a_person", [
    (_log("sending"), True), (_log("failed", acceptance="unknown"), True),
    (_log("pending", acceptance="unknown"), False),  # a person pressed Retry
    (_log("failed", acceptance="definite_nonacceptance"), False),
    (_log("sending", source_kind="bookings.booking"), False), (_log("sending", source_kind=""), False),
])
def test_only_a_person_repeats_an_invite_that_may_have_arrived(log, only_a_person):
    assert mail_retry_policy.only_a_person_may_repeat(log) is only_a_person


def test_the_worker_leaves_an_unanswered_invite_alone(monkeypatch):
    log = _log("failed", acceptance="unknown")
    log.makerspace_id = None
    query = SimpleNamespace(first=lambda: log)
    manager = SimpleNamespace(filter=lambda **_kw: query, only=lambda *_a: SimpleNamespace(filter=lambda **_kw: query),
                              select_for_update=lambda: SimpleNamespace(filter=lambda **_kw: query))
    monkeypatch.setattr(tasks.EmailLog, "objects", manager)
    monkeypatch.setattr(tasks.transaction, "atomic", nullcontext)
    monkeypatch.setattr("apps.integrations.dispatch_outbox.admit_held_email", lambda row, **_more: True)
    monkeypatch.setattr("apps.encryption.write_fence.assert_mapped_write_allowed", lambda pk: None)
    assert tasks._claim_log(5) is None


@pytest.mark.parametrize("stale,status", [(True, "failed"), (False, "sending")])
def test_a_broken_off_invite_is_shown_as_not_confirmed_once_its_worker_is_gone(monkeypatch, stale, status):
    log, saved = _log("sending"), []
    log.lease_token = "old"
    log.save = lambda update_fields: saved.append(update_fields)
    monkeypatch.setattr("apps.integrations.services.sending_claim_is_stale", lambda row: stale)
    invites._settle_broken_off(log)
    assert (log.status, bool(saved), log.lease_token != "old") == (status, stale, stale)
    assert invites._outcome(log) == "unconfirmed"


def test_a_later_refusal_does_not_undo_an_unanswered_attempt():
    log = _log("failed")
    mail_retry_policy.note_acceptance(log, refused=True)
    assert log.source_metadata["acceptance"] == "definite_nonacceptance" and log.error == ""
    mail_retry_policy.note_acceptance(log, refused=False)
    mail_retry_policy.note_acceptance(log, refused=True)
    assert log.source_metadata["acceptance"] == "unknown" and log.error == mail_retry_policy.NOT_CONFIRMED

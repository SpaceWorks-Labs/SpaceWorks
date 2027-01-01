"""Scanner round r41, part 1: limits against ``now`` on columns the scanner's names did not cover.

Guest passes, reminder discovery, submission checks, upload receipts and stale mail: rows one microsecond before, at
and after the limit, answered by the function's own query.
"""
from contextlib import nullcontext
from types import SimpleNamespace as NS

from tests.census.round11_r40a_00_census_D04 import Rows, STEPS, case_of, no_db, nothing, row, table
from tests.census.scenarios_census_D04 import EDGE

_M = "makerspaces.guest_pass_"
LATER = (False, False, True)  # valid only while the limit is still ahead
DUE = (True, True, False)


def taken_back(invoke, case, patch):
    from apps.events import guest_pass_reconcile as module
    from apps.makerspaces.models import GuestPass
    space = case.space()
    held = lambda pk, until, **fields: row(pk, **{
        "makerspace": space, "kind": GuestPass.Kind.EVENT, "status": GuestPass.Status.REVOKED, "valid_until": until,
        "revoked_by": 3, "revoked_reason": "", "holder_id": pk, **fields})
    own = held(9, case.now + EDGE, revoked_by=None, revoked_reason=module.CANCEL_REASON)
    table(patch, GuestPass, *[held(i, case.now + step) for i, step in enumerate(STEPS)], own)
    assert list(invoke(space, case.now)) == [2], case.name  # a pass that ran out, or ended by itself, is not staff's


def discover(invoke, case, patch):
    from apps.events.mentoring.models_rounds import MentorNotificationIntent
    space = case.space()
    note = lambda pk, at: row(pk, makerspace=space, delivered_at=None, attempts=0, request=NS(practice_run_id=None),
                              available_at=at, generation=1)
    table(patch, MentorNotificationIntent, *[note(i, case.now + step) for i, step in enumerate(STEPS)])
    found = [item.subject for item in invoke(space, case.now, 10, None, kind="help")]
    assert found == ["0:1", "1:1"], (case.name, found)


class _Kickoff(Rows):
    def alias(self, **made):
        for item in self.rows:
            for name, expression in made.items():
                values = (_path(item, part.name) for part in expression.source_expressions)
                setattr(item, name, next((v for v in values if v is not None), None))
        return self


def _path(item, path):
    for part in path.split("__"):
        item = None if item is None else getattr(item, part)
    return item


def enqueue(invoke, case, patch):
    from apps.events.models_r2_l2 import SubmissionIntegrityCheck
    from apps.events.submissions.models_projects import SubmissionSnapshot
    space = case.space()
    # The write admission and the space lock have their own tests; here only the kickoff limit is answered.
    from apps.encryption import events_admission
    from apps.events.submissions import integrity_jobs
    no_db(patch)
    patch.setattr(events_admission, "strict_scope", lambda *a, **k: nullcontext())
    patch.setattr(integrity_jobs, "lock_makerspace", nothing)

    def snapshot(pk, opens, starts):
        event = NS(makerspace=space, starts_at=starts,
                   hackathon_config=NS(enabled=True, submission_opens_at=opens))
        return row(pk, integrity_check=None, submission=NS(event=event, event_id=7))

    made = []
    patch.setattr(SubmissionIntegrityCheck, "objects", NS(get_or_create=lambda snapshot_id, defaults: (
        made.append(snapshot_id), True)))
    for step, started in zip(STEPS, DUE):
        for opens, starts in ((case.now + step, case.now + EDGE), (None, case.now + step)):
            made.clear()
            table(patch, SubmissionSnapshot, snapshot(1, opens, starts), kind=_Kickoff)
            assert invoke(space, case.now) == int(started), (case.name, step, opens)


def backlog(invoke, case, patch):
    from apps.evidence.models import EvidenceAbandonedUploadReceipt
    table(patch, EvidenceAbandonedUploadReceipt,
          *[row(i, next_reconcile_at=case.now + step) for i, step in enumerate(STEPS)])
    assert invoke(case.now) == {"receipts_total": 3, "receipts_due": 2}, case.name


def stale_rows(invoke, case, patch):
    from apps.integrations import stale_pending as module
    old = case.now - module.STALE_AFTER
    log = lambda pk, retry, updated=old: row(pk, status="pending", updated_at=updated, error="", email_retry_at=retry,
                                             source_kind="other", created_at=old)
    table(patch, module.EmailLog, *[log(i, case.now + step) for i, step in enumerate(STEPS)], log(3, None),
          log(4, None, old + EDGE))
    for pk, step in enumerate(STEPS, start=5):  # security mail waits a little longer before it counts as stale
        item = log(pk, None)
        item.source_kind, item.created_at = module.SECURITY, case.now - module.SECURITY_WAIT + step
        module.EmailLog.objects.rows.append(item)
    assert sorted(r.pk for r in invoke(module.EmailLog, case.now)) == [0, 1, 3, 5], case.name


def invite_keys(invoke, case, patch):
    from apps.makerspaces import guest_pass_invites as module
    patch.setattr(module, "invite_key", lambda space, email: email)
    rows = Rows(*[row(i, valid_until=case.now + step, status="issued", holder=NS(email=str(i)))
                  for i, step in enumerate(STEPS)])
    assert invoke(rows, None, case.now, ("issued",)) == {"2"}, case.name


def places(invoke, case, patch):
    from apps.makerspaces import guest_pass_invites as module
    patch.setattr(module, "todays", lambda *args: Rows(row(1, withdrawn_at=None, invite_key="typed")))
    patch.setattr(module, "_given_back", lambda *args: set())
    for step, live in zip(STEPS, LATER):
        table(patch, module.GuestPass, row(2, makerspace=None, sponsor=4, issued_by=5,
                                           status=next(iter(module.GuestPass.LIVE_STATUSES)),
                                           valid_until=case.now + step))
        assert invoke(4, None, case.now) == 1 + int(live), (case.name, step)


def ended(invoke, case, patch):
    from apps.makerspaces.models import GuestPassInvite
    table(patch, GuestPassInvite, *[row(i, valid_until=case.now + step) for i, step in enumerate(STEPS)])
    assert [r.pk for r in invoke(case.now)] == [0, 1], case.name


def open_offers(invoke, case, patch):
    from apps.makerspaces.models import GuestPassInvite
    space = case.space()
    offer = lambda pk, until: row(pk, makerspace=space, origin=GuestPassInvite.Origin.STAFF, guest_pass=None,
                                  withdrawn_at=None, valid_until=until)
    table(patch, GuestPassInvite, *[offer(i, case.now + step) for i, step in enumerate(STEPS)])
    assert [r.pk for r in invoke(space, case.now)] == [2], case.name


CASES = dict((
    case_of("events.guest_pass_reconcile", "_taken_back_by_staff", taken_back),
    case_of("events.reminders_programme", "discover", discover),
    case_of("events.submissions.integrity_jobs", "enqueue_checks", enqueue),
    case_of("evidence.abandoned_upload_reconciliation", "receipt_backlog", backlog),
    case_of("integrations.stale_pending", "_rows", stale_rows),
    case_of(_M + "invites", "_keys", invite_keys),
    case_of(_M + "invites", "places_used", places),
    case_of(_M + "sponsoring", "ended_invites", ended),
    case_of(_M + "staff_invites", "_open", open_offers),
))

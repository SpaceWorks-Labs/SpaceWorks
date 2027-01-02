"""Round 11 lane ``el``, shapes B and C (decision 760).

B - instant comparators whose collaborators are looked up by name in the function's own module (a policy row, a
feature switch, a window helper). Each witness replaces ONLY that collaborator with a literal and runs the real
comparison. C - persisted worlds: a stored row carries the decisive instant and the real queryset decides.
Same boundary contract as shard 02: ``end`` (next local midnight in New York) minus/at/plus one microsecond.
"""
from contextlib import nullcontext
from datetime import datetime, time, timedelta
from importlib import import_module
from types import SimpleNamespace as NS
from uuid import uuid4

from django.conf import settings
from django.utils import formats

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_el_02_census_D04 import NY, UTC, check, code_of, edges, stamp
from tests.census.scenarios_census_D04 import EDGE, key
from apps.accounts.constants import VERIFICATION_CHALLENGE_MAX_ATTEMPTS


def swap(patch, module, **names):
    target = import_module(module)
    for name, value in names.items():
        patch.setattr(target, name, value)


def quiet_window(case, invoke, patch):
    swap(patch, "apps.integrations.quiet_hours", feature_enabled=lambda space, feature: True,
         timing_policy=lambda space: NS(channels={"push"}, quiet_start=time(22), quiet_end=time(7)))
    space, day = case.space(), case.date
    start = datetime(day.year, day.month, day.day, 22, tzinfo=NY).astimezone(UTC)
    nxt = day + timedelta(days=1)
    morning = datetime(nxt.year, nxt.month, nxt.day, 7, tzinfo=NY).astimezone(UTC)
    for at, want in zip((start - EDGE, start, start + EDGE), (None, morning, morning), strict=True):
        assert invoke(space, "push", at) == want, at
    assert invoke(space, "push", morning - EDGE) == morning and invoke(space, "push", morning) is None
    assert invoke(space, "sms", start) is None  # a channel outside the policy is never held


def mail_retry(case, invoke, patch):
    swap(patch, "apps.integrations.mail_providers.outbox", free_profile=lambda: True)
    end = case.bounds[1]
    log = NS(source_kind="mail.test", attempts=0, email_retryable=True, email_retry_at=end)
    check(case, patch, lambda at: invoke(log, now=at), (False, True, True))
    assert invoke(NS(**{**vars(log), "email_retry_at": None}), now=end) is True
    assert invoke(NS(**{**vars(log), "email_retryable": False}), now=end + EDGE) is False


def pickup_window(case, invoke, patch):
    swap(patch, "apps.hardware_requests.pickup_windows", feature_enabled=lambda space, feature: True,
         LoanReservationPolicy=NS(for_makerspace=lambda space: NS(reservation_max_days_ahead=3)))
    now, space, gate = case.now, case.space(), timedelta(minutes=5)

    def verdict(start, until=None):
        try:
            invoke(space, start, until, now=now)
        except Exception as error:
            assert type(error).__name__ == "RequestValidationError"
            return "refused"
        return "ok"
    assert [verdict(now - gate + d) for d in (-EDGE, timedelta(0), EDGE)] == ["refused", "ok", "ok"]
    ahead = now + timedelta(days=3)  # absolute 72 hours, whatever the clock changes in between
    assert [verdict(ahead + d) for d in (-EDGE, timedelta(0), EDGE)] == ["ok", "ok", "refused"]
    assert [verdict(now, now + d) for d in (-EDGE, timedelta(0), EDGE)] == ["refused", "refused", "ok"]


def pickup_deadline(case, invoke, patch):
    swap(patch, "apps.hardware_requests.pickup_windows", feature_enabled=lambda space, feature: True,
         LoanReservationPolicy=NS(for_makerspace=lambda space: NS(pickup_window_hours=24)),
         effective_pickup_deadline=lambda space, deadline: deadline)
    now = case.now
    request = NS(makerspace=case.space(), pickup_until=None, pickup_from=None)
    assert invoke(request, now=now) == now + timedelta(hours=24)  # elapsed hours, not "tomorrow"
    request.pickup_from = now + timedelta(hours=2)
    assert invoke(request, now=now) == now + timedelta(hours=26)
    request.pickup_until = now + timedelta(hours=5)
    assert invoke(request, now=now) == request.pickup_until  # the member's own window end wins


def guest_cap(case, invoke, patch):
    end = case.bounds[1]
    swap(patch, "apps.hardware_requests.guest_lending", borrowing_pass=lambda space, who, at: object(),
         pass_entitlements=lambda row: NS(on_site_only=True, due_by=end), _last_open_close=lambda space, row: "closing")
    space = case.space()
    check(case, patch, lambda at: invoke(space, object(), at), (end - EDGE, end, "closing"))
    try:
        invoke(space, object(), end + EDGE, staff_entered=True)
    except Exception as error:
        assert type(error).__name__ == "GuestPassError"
    else:
        raise AssertionError("staff entry past the pass end was accepted")


def loan_reminder(case, invoke, patch):
    end = case.bounds[1]
    items = NS(select_related=lambda *names: NS(order_by=lambda *fields: [NS(product=NS(name="Drill"))]))  # b85a1aea4: the line names the items
    swap(patch, "apps.hardware_requests.loan_reminders", _current=lambda space, row, now=None: NS(pk=5, return_due_at=end, requester="borrower", items=items))
    space, row = case.space(), NS(kind="reminder")
    spoken = []
    patch.setattr("config.locale_resolution.override_for", lambda *_rest, **given: spoken.append(given["user"]) or nullcontext())  # decision 2131
    local = f"{formats.date_format(end.astimezone(NY), 'DATETIME_FORMAT')} {end.astimezone(NY):%Z}"
    for at, level in zip(edges(case), ("info", "info", "warning"), strict=True):
        message = invoke(space, row, at, NY)
        assert message.level == level and local in message.body, at  # overdue only strictly after the due instant
    assert spoken == ["borrower"] * 3  # the reminder is worded in the borrower's language


def reimbursement_due(case, invoke, patch):
    end, programme = case.bounds[1], NS(claim_due_at="programme-default")
    for text in (stamp(end), stamp(end).replace("Z", "+00:00")):
        assert invoke(NS(claim_due_at=None, calculation_snapshot={"claim_due_at": text}), programme) == end
    assert invoke(NS(claim_due_at=None, calculation_snapshot={}), programme) == "programme-default"
    # 3d26d3dbf: a date stored on the award itself wins over the accepted snapshot.
    assert invoke(NS(claim_due_at=end, calculation_snapshot={"claim_due_at": stamp(end + timedelta(days=1))}), programme) == end


def roster_lifetime(case, invoke, patch):
    end, hours = case.bounds[1], settings.EVENT_CHECKIN_ROSTER_LIFETIME_HOURS
    swap(patch, "apps.events.checkin_policy", window_for=lambda event: NS(sync_deadline=end))
    start = end - timedelta(hours=hours)
    for now, want in zip((start - EDGE, start, start + EDGE), (end - EDGE, end, end), strict=True):
        assert invoke(NS(), now=now) == want, now  # the lifetime is capped at the sync deadline


def claim_expiry(case, invoke, patch):
    end = case.bounds[1]
    swap(patch, "apps.events.mentoring.help_expiry", deadline=lambda row, event: end)
    row = NS(claim_generation=1, type=NS(claim_minutes=15))
    start = end - timedelta(minutes=15)
    for now, want in zip((start - EDGE, start, start + EDGE), (end - EDGE, end, end), strict=True):
        values = invoke(row, NS(), now)
        assert values["claim_expires_at"] == want and values["claim_generation"] == 2, now


def upload_window(case, invoke, patch):
    end = case.bounds[1]
    swap(patch, "apps.events.submissions.stage_runtime", team_cutoff=lambda context: end + timedelta(days=30))
    context = NS(late_policy="accept")
    call = lambda now: code_of(lambda: invoke(context, now=now, expires_at=end))
    assert invoke(context, now=end - timedelta(seconds=1), expires_at=end) == end
    assert [call(end), call(end + EDGE)] == ["uploads_closed", "uploads_closed"]  # sub-second remainders floor to zero
    swap(patch, "apps.events.submissions.stage_runtime", team_cutoff=lambda context: end)
    hard = NS(late_policy="reject")
    assert code_of(lambda: invoke(hard, now=end, expires_at=end + timedelta(days=1))) == "uploads_closed"


def speaker_history(case, invoke, patch):
    end = case.bounds[1]
    swap(patch, "apps.events.speaker_history", speaking_rows=lambda user, space: [NS(event="E", pk=9)],
         _occurred_at=lambda speaker: end)
    sizes = [len(invoke(object(), object(), now=at)) for at in edges(case)]
    assert sizes == [0, 1, 1]  # an appearance counts from its own instant (<= now)
    assert invoke(object(), object(), now=end)[0].occurred_at == end


def recurrence_end(case, invoke, patch):
    day = case.date
    last = datetime(day.year, day.month, day.day, 22, tzinfo=NY).astimezone(UTC)
    series = NS(recurrence_rule="FREQ=DAILY;COUNT=1", dtstart_local_date=day, dtstart_local_time=time(22),
                recurrence_timezone="America/New_York")
    for now, done in zip((last - EDGE, last, last + EDGE), (False, True, True), strict=True):
        assert invoke(series, now=now) is done, now  # exhausted once nothing occurs AFTER now
    assert invoke(NS(**{**vars(series), "recurrence_rule": "FREQ=DAILY"}), now=last + EDGE) is False


def stage_rank(case, invoke, patch):
    start, end = case.bounds
    manager = NS(filter=lambda **values: NS(exists=lambda: False))
    swap(patch, "apps.events.staged_forms.milestone_models", EventStageMilestone=NS(objects=manager))
    subject = NS(event=NS(starts_at=start, ends_at=end), owner_member_id=1, application=None,
                 registration=NS(status="registered"))
    for now, rank in zip(edges(case), (4, 5, 5), strict=True):
        assert invoke(subject, now) == rank, now
    assert invoke(subject, start - EDGE) == 3  # registered but the event has not begun


def challenge_liveness(case, invoke, patch):
    from apps.accounts.models_email import EmailVerificationChallenge
    world, stranger = seed_world(case.now), seed_world(case.now)
    end, mail = case.bounds[1], "member@example.test"
    base = dict(email=mail, code_digest="x", expires_at=end)
    live = EmailVerificationChallenge.objects.create(user=world.actor, **base)
    EmailVerificationChallenge.objects.create(user=world.actor, consumed_at=case.now, **base)
    EmailVerificationChallenge.objects.create(user=world.actor, failed_attempts=VERIFICATION_CHALLENGE_MAX_ATTEMPTS, **base)
    EmailVerificationChallenge.objects.create(user=stranger.actor, **base)
    for at, rows in zip(edges(case), ([live.pk], [], []), strict=True):
        assert [row.pk for row in invoke(world.actor, mail, at)] == rows, at


def retired_key(case, invoke, patch):
    from apps.encryption.models_rotation import RetiredPublishableKey
    world = seed_world(case.now)
    end, token = case.bounds[1], uuid4().hex[:30]
    RetiredPublishableKey.objects.create(makerspace=world.space, key=token, valid_until=end)
    for at, want in zip(edges(case), (world.space.pk, None, None), strict=True):
        assert invoke(token, now=at) == want, at
    assert invoke("", now=end - EDGE) is None and invoke("unknown", now=end - EDGE) is None


def hosting_verification(case, invoke, patch):
    from apps.hosting_requests.models import HostingRequest
    from apps.hosting_requests.verification import RECOVERY_WINDOW
    from tests.hosting_requests.helpers import public_row
    end = case.bounds[1]
    row, _ = public_row(HostingRequest.Status.PENDING_VERIFICATION, verification_expires_at=end - RECOVERY_WINDOW)
    for at, listed in zip(edges(case), (False, True, True), strict=True):
        assert [r.pk for r in invoke(at)] == ([row.pk] if listed else []), at


def hosting_retention(case, invoke, patch):
    from apps.hosting_requests.models import HostingRequest
    from apps.hosting_requests.retention import RETENTION
    from tests.hosting_requests.helpers import public_row
    end = case.bounds[1]
    row, _ = public_row(HostingRequest.Status.WITHDRAWN, withdrawn_at=end)
    for shift, listed in zip((-EDGE, timedelta(0), EDGE), (False, False, True), strict=True):
        assert [r.pk for r in invoke(end + RETENTION + shift)] == ([row.pk] if listed else []), shift
    assert HostingRequest.objects.filter(pk=row.pk).exists()  # a discovery read never deletes


def hosting_invitation(case, invoke, patch):
    from django.http import Http404
    from django.utils import timezone
    from tests.hosting_requests.helpers import invited_row
    end = case.bounds[1]
    row, raw = invited_row(invite_expires_at=end)
    for at, live in zip(edges(case), (True, False, False), strict=True):
        patch.setattr(timezone, "now", lambda at=at: at)
        try:
            found = invoke(raw, lock=False)
        except Http404:
            assert not live, at
        else:
            assert live and found.pk == row.pk, at


def evidence_candidates(case, invoke, patch):
    from apps.evidence.models import EvidencePhoto
    world = seed_world(case.now)
    photo = EvidencePhoto.objects.create(makerspace=world.space, evidence_type=EvidencePhoto.EvidenceType.ISSUE,
                                         object_key=f"evidence/{uuid4().hex}", uploaded_by=world.actor)
    _, days, _ = invoke(world.space, as_of=photo.created_at)
    cutoff = photo.created_at + timedelta(days=days)  # absolute elapsed days: the row turns eligible AT this instant
    for shift, listed in zip((-EDGE, timedelta(0), EDGE), (False, True, True), strict=True):
        rows, _, _ = invoke(world.space, as_of=cutoff + shift)
        assert [r.pk for r in rows] == ([photo.pk] if listed else []), shift


def outbox_ready(case, invoke, patch):
    end = case.bounds[1]
    envelope = NS(pk=1, source_kind="census", stream="census", event="census.ordinary", available_at=end)
    check(case, patch, lambda at: invoke(envelope, now=at), (False, True, True))
    envelope.available_at = None
    assert invoke(envelope, now=end) is True


def validation_lease(case, invoke, patch):
    end = case.bounds[1]
    swap(patch, "apps.events.staged_forms.upload_workflow", record=lambda *args, **kwargs: None)

    def attempt(now):
        asset = NS(pk=3, state="uploaded", lease_until=end, lease_token=None, attempts=0, version=1,
                   event=NS(makerspace=None), save=lambda **kwargs: None)
        try:
            token = invoke(asset, now=now)
        except Exception:
            return "busy"
        assert asset.state == "validating" and asset.lease_until == now + timedelta(minutes=5) and token == asset.lease_token
        return "claimed"
    assert [attempt(at) for at in edges(case)] == ["busy", "claimed", "claimed"]  # an expired lease may be re-claimed


_WITNESSES = (
    ("integrations.quiet_hours", "quiet_until", quiet_window, False),
    ("integrations.mail_providers.outbox", "claim_due", mail_retry, False),
    ("hardware_requests.pickup_windows", "validate_window", pickup_window, False),
    ("hardware_requests.pickup_windows", "deadline_at_accept", pickup_deadline, False),
    ("hardware_requests.guest_lending", "cap_due", guest_cap, False),
    ("hardware_requests.loan_reminders", "build_reminder", loan_reminder, False),
    ("event_reimbursements.accepted_policy", "claim_due", reimbursement_due, False),
    ("events.checkin_policy", "roster_expiry", roster_lifetime, False),
    ("events.mentoring.help_expiry", "claim_values", claim_expiry, False),
    ("events.submissions.upload_deadlines", "upload_deadline", upload_window, False),
    ("events.speaker_history", "contributions_for", speaker_history, False),
    ("events.services_recurrence", "recurrence_exhausted", recurrence_end, False),
    ("events.staged_forms.lifecycle", "reached_rank", stage_rank, False),
    ("hardware_requests.contact_verification", "_usable", challenge_liveness, True),
    ("encryption.publishable_keys", "makerspace_id_for_retired_key", retired_key, True),
    ("hosting_requests.retention", "_expired_unverified", hosting_verification, True),
    ("hosting_requests.retention", "_dead_unredacted", hosting_retention, True),
    ("hosting_requests.workflow", "_live_invitation", hosting_invitation, True),
    ("evidence.retention_policy", "object_candidates", evidence_candidates, True),
    ("integrations.notification_outbox", "ready", outbox_ready, False),
    ("events.staged_forms.upload_workflow", "claim_validation_locked", validation_lease, False),
)


def adapter(operation, witness):
    def exercise(invoke, scenario, patch):
        witness(scenario, invoke, patch)
    return callable_case(operation, exercise)


CASES = {key(module, name): adapter(key(module, name), witness) for module, name, witness, _ in _WITNESSES}
DATABASE_CASES = {key(module, name) for module, name, _, database in _WITNESSES if database}

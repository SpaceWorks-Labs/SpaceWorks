"""Round 11 lane ``el``, round 3, shape D: an instant rendered/compared on the space's or event's own wall clock.

Same contract as shards 02/03: the decisive instant is the scenario day's local midnight (``bounds[0]``) or the next
one (``bounds[1]``), probed one microsecond either side, and every expectation is built independently with
``ZoneInfo`` (never by calling the function's own helper). Collaborators looked up by name in the function's module
are replaced by literals with ``swap``; the comparison/formatting under test is the real code.
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from apps.integrations.delivery_lease import LeaseLost
from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_el_02_census_D04 import NY, check, code_of, edges, freeze
from tests.census.round11_el_03_census_D04 import swap
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def local(at):
    return at.astimezone(NY)


def day_edges(case):
    """Instants around local midnight and the local DATE each one must render as (previous day, then the day)."""
    return list(zip(edges(case, 0), ((case.date - DAY), case.date, case.date), strict=True))


def named_space(case):
    return NS(**vars(case.space()), name="Census space")


def certificate_date(case, invoke, patch):
    for at, day in day_edges(case):
        assert invoke(NS(event_timezone_name="America/New_York", event_starts_at=at)) == f"{day.day} {day:%B %Y}", at


def certificate_merge(case, invoke, patch):
    swap(patch, "apps.events.certificates.merge", frozen_merge=lambda row: {}, _frozen=lambda row: False)
    for at, day in day_edges(case):
        row = NS(event_timezone_name="America/New_York", event_starts_at=at, recipient_name="Ada", event_title="Event",
                 issuer_name="Space", issued_at=case.now, serial=7)
        assert invoke(row)["eventDate"] == f"{day:%d %B %Y}", at


def issue_date(case, invoke, patch):
    """FIX-776: the printed issue date is the day on the SPACE's own clock, never the stored UTC day."""
    for at, day in day_edges(case):
        assert invoke(NS(timezone="America/New_York"), at) == f"{day:%d %B %Y}", at


class _Rows(list):
    """The two queryset calls ``snapshots`` makes on a result list: ``select_related`` and ``first``."""

    def select_related(self, *names):
        return self

    def first(self):
        return self[0] if self else None


def badge_issue_date(case, invoke, patch):
    """FIX-798: the printed badge ``issueDate`` is the day on the SPACE's own clock, never the stored UTC day."""
    swap(patch, "apps.events.contributions.crew_reads", crew_labels=lambda event, ids: {})
    for at, day in day_edges(case):
        registration = NS(pk=7, name="Census attendee", member_id=None)
        qr = NS(registration=registration, registration_id=7, credential_generation=1, pk=3)
        job = NS(resources=NS(filter=lambda **kw: _Rows([qr] if kw.get("kind") == "qr" else [])),
                 event=NS(title="Census", starts_at=at, makerspace=named_space(case),
                          timezone_name="America/Los_Angeles"), event_id=1, created_at=at,
                 expires_at=at + DAY, template_revision_id=5, stock="a4")
        (snapshot,) = invoke(job)
        printed = dict(snapshot.authorized_fields)
        assert printed["issueDate"] == f"{day:%d %B %Y}", at
        # The event's own day: these instants are still the evening before in Los Angeles.
        assert printed["eventDate"] == f"{at.astimezone(ZoneInfo('America/Los_Angeles')):%d %B %Y}", at


def event_local(case, invoke, patch):
    for at, day in day_edges(case):
        assert invoke(NS(timezone_name="America/New_York"), at).date() == day, at
    assert invoke(NS(timezone_name="Not/AZone"), case.now) == case.now  # an unknown zone leaves the instant alone


def share_lines(case, invoke, patch):
    swap(patch, "apps.events.online_delivery", public_mode=lambda event: None)
    for at, _ in day_edges(case):
        event = NS(timezone_name="America/New_York", starts_at=at, location="Hall", makerspace=NS(location=""))
        when, where, chip = invoke(event)
        assert when == f"{local(at):%a %d %b %Y} · {local(at):%H:%M} {local(at).tzname()}", at
        assert where == "Hall" and chip == ""


def outcome_date(case, invoke, patch):
    for at, _ in day_edges(case):
        assert invoke(at.isoformat(), case.space()) == local(at).strftime("%Y-%m-%d %H:%M %Z"), at
    assert str(invoke("", case.space())) == "No deadline"


def mail_backoff(case, invoke, patch):
    swap(patch, "apps.integrations.mail_providers.delivery", definite_nonacceptance=lambda exc: False)
    freeze(patch, case.now)
    for attempts, seconds in ((0, 60), (5, 1920), (6, 3600), (12, 3600)):  # elapsed seconds, capped at an hour
        log = NS(source_kind="mail", source_metadata={}, attempts=attempts, email_retryable=None, email_retry_at=None)
        invoke(log, Exception("boom"))
        assert log.email_retry_at == case.now + timedelta(seconds=seconds) and log.email_retryable is True, attempts


def mail_deferral(case, invoke, patch):
    swap(patch, "apps.integrations.mail_providers.outbox", audit=NS(record=lambda *args, **kwargs: None))
    freeze(patch, case.now)

    # The world claims the row first: the log holds the lease token the claim issued, and the worker's write
    # is the same conditional (pk, lease_token) UPDATE as production, against an in-memory one-row table.
    table = {1: "claimed-token"}
    written = []

    def conditional_update(log, update_fields):
        if table.get(log.pk) != log.lease_token:
            raise LeaseLost(log.pk)
        written.append({name: getattr(log, name) for name in update_fields if name != "updated_at"})
    swap(patch, "apps.integrations.delivery_lease", lease_save=conditional_update)

    def deferred(code, retry_at):
        log = NS(pk=1, lease_token="claimed-token", status=None, error=None, email_retryable=None,
                 email_retry_at=None, source_kind="mail", makerspace=None)
        invoke(log, NS(code=code, retry_at=retry_at))
        assert written[-1] == {"status": log.status, "error": log.error, "email_retry_at": log.email_retry_at,
                               "email_retryable": log.email_retryable}
        return log
    waiting = deferred("email_tick_budget_exhausted", None)
    assert waiting.email_retry_at == case.now + timedelta(minutes=10) and waiting.email_retryable is True
    explicit = deferred("x", case.bounds[1])
    assert explicit.email_retry_at == case.bounds[1] and explicit.email_retryable is True
    assert deferred("x", None).email_retryable is False


def tier_chain(case, invoke, patch):
    end = case.bounds[1]
    tiers = [NS(pk=1, sales_end_at=end, capacity=0), NS(pk=2, sales_end_at=None, capacity=0),
             NS(pk=3, sales_end_at=None, capacity=0)]
    swap(patch, "apps.events.ticket_tiers", _chains=lambda event: {"g": tiers})
    check(case, patch, lambda at: invoke(NS(), now=at), ({2, 3}, {3}, {3}))  # a tier opens when the earlier one ends


def gallery_closed(case, invoke, patch):
    end = case.bounds[1]
    swap(patch, "apps.events.submissions.stage_runtime", base_cutoff=lambda stage, event: end)
    check(case, patch, lambda at: invoke(NS(event=NS())), (False, False, True), clock=True)


def lease_state(case, invoke, patch):
    swap(patch, "apps.events.mentoring.projections", envelope=lambda row: {})
    row = NS(expires_at=case.bounds[1], lease_uuid="u", generation=1, heartbeat_at=None, team_id=1, round_id=2)
    check(case, patch, lambda at: invoke(row)["state"], ("active", "expired", "expired"), clock=True)


def replay_live(case, invoke, patch):
    swap(patch, "apps.hardware_requests.replay_execute", assert_write_allowed=lambda space_id: None,
         age=lambda envelope, lease: None, check_predecessor=lambda command: None)
    command, identity = NS(makerspace_id=1, expires_at=case.bounds[1]), NS(live=lambda kind: (NS(makerspace_id=1), "l", "u"))

    def attempt(at):
        freeze(patch, at)
        try:
            invoke(command, identity, {"kind": "k"})
        except Exception as error:
            assert type(error).__name__ == "ReplayFailure"
            return "refused"
        return "ok"
    assert [attempt(at) for at in edges(case)] == ["ok", "refused", "refused"]


def review_panel(case, invoke, patch):
    from apps.events.hackathons.admission_stage_review import AdmissionStage
    end = case.bounds[1]
    swap(patch, "apps.events.hackathons.admission_stage_review", _active=lambda actor: True,
         is_servable=lambda space: True, module_enabled=lambda space, module: True, on_panel=lambda actor, stage: True,
         require_feature=lambda event: None)

    def stage(opens, closes):
        return NS(event=NS(makerspace=None), state=AdmissionStage.State.OPEN, opens_at=opens, closes_at=closes)
    both = ("stage_not_open", "ok", "ok")
    check(case, patch, lambda at: code_of(lambda: invoke(None, stage(end, None))), both, clock=True)
    check(case, patch, lambda at: code_of(lambda: invoke(None, stage(None, end))), ("ok", "stage_not_open", "stage_not_open"),
          clock=True)


def resume_asset(case, invoke, patch):
    asset = NS(event_id=1, member_id=2, purpose="resume", state="ready", current=True, expires_at=case.bounds[1])
    swap(patch, "apps.events.judging.sponsor_consent_workflow", runtime=lambda: NS(participant_asset=lambda pk: asset))
    check(case, patch, lambda at: code_of(lambda: invoke(1, 2, 3)), ("ok", "asset_expired", "asset_expired"), clock=True)


def report_gate(case, invoke, patch):
    swap(patch, "apps.events.report_subject", event_authority=NS(require=lambda *args: None))
    event, definition = NS(ends_at=case.bounds[1]), NS(key="event-attendance-pdf")

    def attempt(at):
        freeze(patch, at)
        try:
            invoke(None, event, definition)
        except Exception:
            return "refused"
        return "ok"
    assert [attempt(at) for at in edges(case)] == ["refused", "ok", "ok"]  # the post-event PDF opens at the end instant


def claim_window(case, invoke, patch):
    end = case.bounds[1]
    row = NS(state="open", info_due_at=None, effective_due_at=end, award=NS(accepted_at=1, request=None))
    swap(patch, "apps.event_reimbursements.receipt_uploads", owned_claim=lambda **values: row)
    swap(patch, "apps.event_reimbursements.attendance", participating=lambda request: True)
    event = NS(ends_at=end - DAY, status="published")

    def attempt(at):
        freeze(patch, at)
        try:
            invoke(event=event, owner_id=1, claim_uuid="u")
        except Exception:
            return "refused"
        return "ok"
    assert [attempt(at) for at in edges(case)] == ["ok", "refused", "refused"]
    assert attempt(event.ends_at - EDGE) == "refused"  # not before the event has ended


def stage_trigger(case, invoke, patch):
    end = case.bounds[1]
    triggered = end - DAY
    swap(patch, "apps.events.staged_forms.trigger_service", trigger_at=lambda definition, subject: triggered,
         schedule=lambda definition, *, subject, triggered_at: NS(opens_at=end))
    definition = NS(state="published", event_id=1, published_at=triggered - DAY)
    check(case, patch, lambda at: invoke(definition, NS(event=NS(pk=1)), now=at) is not None, (False, True, True))


def equipment_due(case, invoke, patch):
    start, end = case.bounds
    swap(patch, "apps.hardware_requests.due_policy", effective_due=lambda space, due: due)
    got = invoke(NS(starts_at=start, ends_at=end, equipment_return_hours=48, makerspace=None))
    assert got == (start, end + timedelta(hours=48))  # elapsed hours, so a DST day cannot shift the return
    assert invoke(NS(starts_at=start, ends_at=None, equipment_return_hours=None, makerspace=None)) == (start, start)


_WITNESSES = (
    ("events.certificates.outputs", "merge_date", certificate_date),
    ("events.certificates.merge", "merge_values", certificate_merge),
    ("events.certificates.merge", "issue_date_label", issue_date),
    ("events.certificates.print_workflow", "snapshots", badge_issue_date),
    ("events.id_cards_tickets", "_event_local", event_local),
    ("events.share_cards", "_lines", share_lines),
    ("hardware_requests.notification_outcomes", "_date", outcome_date),
    ("integrations.mail_providers.outbox", "failed_delivery", mail_backoff),
    ("integrations.mail_providers.outbox", "defer_delivery", mail_deferral),
    ("events.ticket_tiers", "blocked_tiers", tier_chain),
    ("events.submissions.stage_gallery", "_closed", gallery_closed),
    ("events.mentoring.projections", "lease", lease_state),
    ("hardware_requests.replay_execute", "_live_command", replay_live),
    ("events.hackathons.admission_stage_review", "require_panel", review_panel),
    ("events.judging.sponsor_consent_workflow", "_asset", resume_asset),
    ("events.report_subject", "authorize", report_gate),
    ("event_reimbursements.receipt_uploads", "require_claim", claim_window),
    ("events.staged_forms.trigger_service", "applicable", stage_trigger),
    ("events.equipment_window", "event_window", equipment_due),
)


def adapter(operation, witness):
    def exercise(invoke, scenario, patch):
        witness(scenario, invoke, patch)
    return callable_case(operation, exercise)


CASES = {key(module, name): adapter(key(module, name), witness) for module, name, witness in _WITNESSES}
DATABASE_CASES = set()

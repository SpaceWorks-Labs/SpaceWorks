"""Lot A of the D04 missing register, shard 05: staged forms, series extension, ticket transfers, tickets and help."""
from contextlib import nullcontext
from datetime import timedelta
from inspect import unwrap
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from tests.census.round11_r40a_00_census_D04 import (
    EDGE, STEPS, Rows, case_of, freeze, matches, no_db, nothing, row, table,
)
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)


def activation(invoke, case, patch):
    from apps.audit import services as audit
    from apps.events import event_authority
    from apps.events.staged_forms import activation_runs as module, transactions, work_models
    freeze(case, patch)
    patch.setattr(audit, "record", nothing)
    patch.setattr(transactions, "require_outer", nothing)
    patch.setattr(event_authority, "can", lambda *a, **_more: True)
    patch.setattr(module, "live_revision", lambda form: NS(pk=1))
    patch.setattr(module, "pending_owner_ids", lambda job, limit: [])
    patch.setattr(module, "require", nothing)
    event = NS(makerspace="own")
    for step, state in zip(STEPS, ("cancelled", "cancelled", "completed")):
        job = row(1, event=event, state="pending", actor="a", effective_due_at=case.now + step, version=1,
                  stage_form=NS(state="published"), pinned_form_revision_id=1, failures=[], cursor=0,
                  participant_ids=[])
        table(patch, work_models.StageActivationJob, job)
        invoke(job_id=1, event=event, locks=NS(account_ids=[]), limit=5)
        assert job.state == state, (case.name, step, job.state)


def publication_stamps(invoke, case, patch):
    from apps.events.staged_forms import stage_workflow as module
    freeze(case, patch)
    patch.setattr(module, "require", nothing)
    patch.setattr(module, "live_revision", lambda row: None)
    patch.setattr(module, "staged", lambda row: NS())
    patch.setattr(module, "validate_definition", nothing)
    patch.setattr(module, "require_stage_schema", nothing)
    event = NS(version=1, save=nothing)
    ctx = NS(replay=None, event=event, actor=None, cas=nothing, audit=nothing, finish=lambda row: row)
    patch.setattr(module, "command", lambda **kw: nullcontext(ctx))

    def stage(state, published_at):
        made = row(3, event=event, state=state, missed_action="none", version=1, current_revision_id=2,
                   current_revision=NS(schema=[], revision=1), draft_settings=None, published_at=published_at,
                   retired_at=None)
        table(patch, module.EventStageForm, made)
        return made
    run = lambda publish: invoke(event_id=1, actor=None, data={}, stage_form_id=3, publish=publish)
    first = stage("draft", None)
    assert run(True).published_at == case.now and first.retired_at is None
    again = stage("published", case.now - EDGE)
    assert run(True).published_at == again.published_at == case.now - EDGE, case.name
    gone = stage("published", case.now - DAY)
    assert run(False).retired_at == case.now and gone.published_at == case.now - DAY


def series_extension(invoke, case, patch):
    from apps.events import tasks as module
    freeze(case, patch)
    seen = []
    series = row(1, status=module.EventSeries.Status.PUBLISHED)
    patch.setattr(module, "lock_series_for_materialization",
                  lambda pk, space, now: seen.append(now) or nullcontext(series))
    patch.setattr(module, "require_module", lambda *a: "space")
    patch.setattr(module, "_materialize_locked", lambda series, actor, now: seen.append(now) or [])
    invoke(1, 2)
    assert seen == [case.now, case.now], (case.name, seen)


def _transfer(case, step):
    return NS(registration=NS(member_id=1, event=NS(starts_at=case.now + step)), from_member_id=1)


def still_acceptable(invoke, case, patch):
    from apps.events import transfer_recipient, transfer_window
    freeze(case, patch)
    patch.setattr(transfer_window, "require_transfers", nothing)
    patch.setattr(transfer_recipient, "require_nothing_owed", nothing)
    for step, ok in zip(STEPS, (False, False, True)):
        assert invoke(_transfer(case, step)) is ok, (case.name, step)


def replaced_offer(invoke, case, patch):
    from apps.events import models, transfer_resend as module, transfers
    freeze(case, patch)
    no_db(patch)
    patch.setattr(module, "lock_audited_rows", lambda rows, **kw: rows)
    patch.setattr(module, "_closed_unsent", lambda *a: True)
    patch.setattr(module, "_acceptable", lambda transfer: True)
    patch.setattr(module, "record", nothing)
    patch.setattr(transfers, "send_offer", nothing)
    for step, sent in zip(STEPS, (False, False, True)):
        offer = lambda pk, space, expires: row(pk, makerspace=space, status="pending", expires_at=expires,
                                               registration=None, registration_id=4, token_digest="")
        table(patch, models.EventTicketTransfer, offer(1, "own", case.now + step), offer(2, "other", case.now + DAY))
        assert invoke("own", 1) is sent, (case.name, step)
        assert invoke("own", 2) is False


def resent_offers(invoke, case, patch):
    from apps.events import models, notice_admission, transfer_resend as module
    from apps.tenant_migration import space_history
    freeze(case, patch)
    patch.setattr(space_history, "only_from_here", lambda rows, field: rows)
    patch.setattr(notice_admission, "run_admitted", lambda event, work: work())
    patch.setattr(module, "_closed_unsent", lambda *a: True)
    tried = []
    patch.setattr(module, "_replace", lambda space, pk: tried.append(pk) or True)
    offer = lambda pk, expires, space="own": row(pk, makerspace=space, status="pending", expires_at=expires,
                                                 registration=NS(event=None))
    table(patch, models.EventTicketTransfer, *[offer(i, case.now + step) for i, step in enumerate(STEPS)],
          offer(9, case.now + DAY, "other"))
    assert invoke("own") == 1 and tried == [2], (case.name, tried)


def offer_expiry(invoke, case, patch):
    from apps.events import transfers as module
    freeze(case, patch)
    for name in ("require_transfers", "require_nothing_owed", "record", "send_offer"):
        patch.setattr(module, name, nothing)
    actor = NS(pk=1, email="a@example.test")
    span = timedelta(days=module.OFFER_DAYS)
    command = unwrap(module.offer_transfer_once)
    for step in STEPS:
        starts = case.now + span + step
        held = row(2, member_id=1, event=NS(makerspace="own", starts_at=starts))
        table(patch, module.EventRegistration, held)
        old = row(3, registration=held, status="pending", decided_at=None)
        made = []

        class Offers(Rows):
            def create(self, **fields):
                made.append(fields)
                return row(8, **fields)
        table(patch, module.EventTicketTransfer, old, kind=Offers)
        command(held, actor=actor, to_email="b@example.test")
        assert made[0]["expires_at"] == min(case.now + span, starts), (case.name, step)
        assert old.decided_at == case.now


def series_counts(invoke, case, patch):
    from apps.events import views_series as module
    freeze(case, patch)
    wanted = []

    class Listing:
        def annotate(self, **aggregates):
            wanted.extend(a.filter.get_source_expressions()[0] for a in aggregates.values())
            return self

        def order_by(self, *fields):
            return self
    patch.setattr(module, "_visible_makerspace", lambda user, pk: "own")
    patch.setattr(module.event_authority, "events_for", lambda *a: Listing())
    patch.setattr(module.EventSeries, "objects", Rows())
    patch.setattr(module, "_Pagination", lambda: NS(paginate_queryset=lambda *a, **k: [],
                                                    get_paginated_response=lambda data: data))
    patch.setattr(module, "event_list_context", lambda *a: {})
    patch.setattr(module, "EventSeriesSummarySerializer", lambda *a, **k: NS(data=[]))
    assert invoke(None, NS(user=None), 1) == [] and len(wanted) == 2
    for condition in wanted:
        for step, future in zip(STEPS, (False, True, True)):
            event = NS(occurrences=NS(status=module.Event.Status.PUBLISHED, starts_at=case.now + step))
            assert matches(event, condition) is future, (case.name, step)


def ticket_time(invoke, case, patch):
    from apps.events import member_ticket_read, views_ticket as module
    patch.setattr(module, "_png_available", lambda registration: True)
    patch.setattr(module, "makerspace_write_boundary", lambda *a, **k: nullcontext())
    patch.setattr(module, "record", nothing)
    zone = "America/New_York"
    event = NS(starts_at=case.now, timezone_name=zone, title="t", location="hall", makerspace=None, makerspace_id=1)
    registration = NS(pk=1, event=event, credential_mode="v1", checkin_token="c", name="n", status="registered")
    patch.setattr(module, "_owned_registration", lambda *a: registration)
    patch.setattr(member_ticket_read, "owner_ticket_read", lambda row, actor, project: project(row))
    lines = []
    patch.setattr(module, "render_confirmation_png", lambda **kw: lines.append(kw["lines"][1]) or b"png")
    # ``project`` is a closure of this view method, so the view is called: it is the closure's owning command.
    module.MemberEventTicketPngView().get(NS(user=None), 1, 1)
    expected = case.now.astimezone(ZoneInfo(zone)).strftime("%d %b %Y %H:%M %Z")
    assert lines == [expected], (case.name, lines)


def ticket_time_case(case, patch):
    ticket_time(None, case, patch)


def open_offer(invoke, case, patch):
    from apps.events import services_write_boundary
    patch.setattr(services_write_boundary, "read_boundary", lambda *a, **k: nullcontext())
    freeze(case, patch)
    for step, shown in zip(STEPS, (False, False, True)):
        transfers = Rows(row(1, status="pending", expires_at=case.now + step, to_email="b@example.test"))
        got = invoke(NS(transfers=transfers, event=None), actor=None)
        assert (got is not None) is shown, (case.name, step)


def recent_waits(invoke, case, patch):
    from apps.events.mentoring import help_facts as module
    freeze(case, patch)
    floor = case.now - timedelta(hours=4)

    def asked(pk, created, event="own"):
        return row(pk, event=event, practice_run_id__isnull=True, practice_run_id=None,
                   first_claimed_at=created + timedelta(minutes=3), created_at=created)
    for step, enough in zip(STEPS, (False, True, True)):
        table(patch, module.EventHelpRequest, *[asked(i, floor + DAY / 12) for i in range(4)],
              asked(4, floor + step), asked(9, case.now, "other"))
        facts = object.__new__(module.HelpFacts)
        facts.event = "own"
        assert ("3 min" in facts.wait_estimate) is enough, (case.name, step, facts.wait_estimate)


CASES = dict((
    case_of("events.staged_forms.activation_runs", "process_activation_locked", activation),
    case_of("events.staged_forms.stage_workflow", "transition", publication_stamps),
    case_of("events.tasks", "_extend_series", series_extension),
    case_of("events.transfer_resend", "_acceptable", still_acceptable),
    case_of("events.transfer_resend", "_replace", replaced_offer),
    case_of("events.transfer_resend", "resend_unsent_offers", resent_offers),
    case_of("events.transfers", "offer_transfer_once", offer_expiry),
    case_of("events.views_series", "EventSeriesListCreateView.get", series_counts),
    (key("events.views_ticket", "MemberEventTicketPngView.get.project"), ticket_time_case),
    case_of("events.member_ticket_read", "open_transfer_offer", open_offer),
    case_of("events.mentoring.help_facts", "HelpFacts.wait_estimate", recent_waits),
))

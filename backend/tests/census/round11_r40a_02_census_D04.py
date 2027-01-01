"""Lot A of the D04 missing register, shard 02: card designs, award reminders, evidence recovery and ID programmes."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest
from django.db.models import Q
from rest_framework.exceptions import ValidationError

from tests.census.round11_r40a_00_census_D04 import (
    EDGE, STEPS, Rows, case_of, freeze, no_db, nothing, row, table,
)

DAY = timedelta(days=1)


def holder_rows(invoke, case, patch):
    from apps.card_designs import batch_cards, holder_samples as module
    from apps.makerspaces import member_unit_scope
    freeze(case, patch)
    cards = Rows(*[row(i, makerspace_id=1, programme_id=2, status="approved", expires_at=case.now + step)
                   for i, step in enumerate(STEPS)],
                 row(7, makerspace_id=1, programme_id=2, status="approved", expires_at=None),
                 row(8, makerspace_id=9, programme_id=2, status="approved", expires_at=case.now + DAY))
    patch.setattr(module, "spec_for", lambda kind: NS(model=lambda: NS(objects=cards)))
    patch.setattr(member_unit_scope, "require_space_wide", nothing)
    patch.setitem(batch_cards.RELATIONS, "programme_card", ())
    design = NS(domain="id_programme", makerspace_id=1, programme_id=2)
    kind, rows = invoke(design, "actor")
    assert kind == "programme_card" and [r.pk for r in rows] == [2, 7], (case.name, [r.pk for r in rows])
    # The ID cards of an event: offered as holders only while still valid.
    from apps.events import unit_scope
    from apps.events.id_cards import LIVE_EVENT_STATUSES
    patch.setattr(unit_scope, "narrow", lambda found, *args: found)
    patch.setitem(batch_cards.RELATIONS, "event_card", ())
    event = NS(status=sorted(LIVE_EVENT_STATUSES)[0])
    cards.rows[:] = [row(i, makerspace_id=1, event_id=3, event=event, status="active", valid_until=case.now + step)
                     for i, step in enumerate(STEPS)]
    design = NS(domain="event_card", makerspace_id=1, event_id=3, ticket_type_id=None, card_role="")
    kind, rows = invoke(design, "actor")
    assert kind == "event_card" and [r.pk for r in rows] == [2], (case.name, [r.pk for r in rows])


def adapter_test(invoke, case, patch):
    from apps.card_designs.image_adapter import provider as module
    freeze(case, patch)
    no_db(patch)
    patch.setattr(module, "client", NS(test_connection=nothing))
    patch.setattr(module, "_config", nothing)
    patch.setattr(module, "lock_makerspaces", nothing)
    patch.setattr(module, "_record", nothing)

    class Adapter:
        complete = True
        pk, updated_at = 1, case.now - DAY
    mine = row(1, updated_at=Adapter.updated_at, last_test_at=None)
    other = row(2, updated_at=Adapter.updated_at, last_test_at=None)
    Adapter.objects = Rows(mine, other)
    got = invoke("actor", Adapter(), scope="makerspace", makerspace=NS(pk=1))
    assert got["tested_at"] == case.now == mine.last_test_at == mine.updated_at and got["ok"] is True
    assert (other.last_test_at, other.updated_at) == (None, Adapter.updated_at), case.name


def cleaned_photo(invoke, case, patch):
    from apps.card_designs import photo_cleanup as module
    freeze(case, patch)
    no_db(patch)
    patch.setattr(module, "lock_makerspace", nothing)
    patch.setattr(module, "_candidate", lambda job: "candidate")

    class Card:
        pk, makerspace_id, photo_object_key = 1, 1, "src"
    card = Card()
    Card.objects = Rows(card)
    for step, expired in zip(STEPS, (True, True, False)):
        job = row(2, makerspace_id=1, result_expires_at=case.now + step, params={"source_key": "src"})
        table(patch, module.CardJob, job)
        if expired:
            with pytest.raises(ValidationError):
                invoke("member_card", card, job)
        else:
            assert invoke("member_card", card, job) == (card, job, "candidate"), (case.name, step)


def claim(invoke, case, patch):
    from apps.card_designs import stored_photo as module
    freeze(case, patch)
    patch.setattr(module, "settings", NS(AWS_STORAGE_BUCKET_NAME="b"))
    released = []
    patch.setattr(module, "record_released_files", released.append)
    mine, other = (row(i, bucket="b", object_key=k, next_reconcile_at=None) for i, k in enumerate(("mine", "theirs")))
    table(patch, module.TenantPurgeObjectReceipt, mine, other)
    invoke("mine")
    assert mine.next_reconcile_at == case.now + timedelta(minutes=5) and other.next_reconcile_at is None, case.name
    assert released == ["mine"]


def email_refusal(invoke, case, patch):
    from datetime import timedelta
    from apps.card_designs.email import EXPLICIT_COOLDOWN
    assert EXPLICIT_COOLDOWN == timedelta(minutes=10)  # the length itself: a changed number fails
    from apps.card_designs import views_holder as module
    from apps.card_designs.email import EXPLICIT_COOLDOWN
    freeze(case, patch)
    spec = NS(standing=lambda card: "live", email=lambda card: "a@example.test")
    patch.setattr(module, "registered", lambda: {"member_card": spec})

    class Card:
        pk, last_emailed_at = 1, None
    card = Card()
    Card.objects = Rows(card)
    texts = []
    for step in STEPS:
        card.last_emailed_at = case.now - EXPLICIT_COOLDOWN + step
        texts.append(str(invoke("failed", "member_card", card)))
    assert texts[0] == texts[1] != texts[2] and "few minutes" in texts[2], (case.name, texts)


def expiring_cards(invoke, case, patch):
    from apps.makerspaces.models import MemberCard
    freeze(case, patch)
    for days in (1, 30):
        limit = case.now + timedelta(days=days)
        card = lambda pk, ends, space="own": row(pk, makerspace=space, revoked_at=None, card_number=pk, membership=NS(
            terms=NS(ends_at=ends, status="active", plan_id=1)))
        table(patch, MemberCard, *[card(i, limit + step) for i, step in enumerate(STEPS)], card(9, limit - DAY, "other"))
        assert list(invoke("own", {"expiring_within_days": days})) == [0, 1], (case.name, days)


def push_failure(invoke, case, patch):
    from apps.card_designs.wallet import push as module
    freeze(case, patch)
    no_db(patch)
    patch.setattr(module, "_lock_space", nothing)
    patch.setattr(module, "space_closed", lambda space: False)
    patch.setattr(module, "audit", NS(record=nothing))
    mine, other = (row(pk, generation=1, push_attempts=0, voided_at=None, last_push_failed_at=None,
                       makerspace=None, platform="apple") for pk in (1, 2))
    table(patch, module.WalletPass, mine, other)
    table(patch, module.WalletDeviceRegistration)
    assert invoke(mine, 1, None, False) is False
    assert (mine.last_push_failed_at, mine.push_attempts) == (case.now, 1), case.name
    assert (other.last_push_failed_at, other.push_attempts) == (None, 0)
    mine.push_attempts = module.MAX_PUSH_ATTEMPTS  # given up: no further retry instant is stored
    assert invoke(mine, 1, None, False) is False and mine.last_push_failed_at is None


def due_passes(invoke, case, patch):
    from datetime import timedelta
    from apps.card_designs.wallet.push import RETRY_VOID_EVERY
    assert RETRY_VOID_EVERY == timedelta(days=1)  # the length itself: a changed number fails
    from apps.card_designs import switches
    from apps.card_designs.wallet import push, service as module
    patch.setattr(switches, "live_holder_q", lambda **kw: Q(holder=True))
    patch.setattr(module, "servable_q", lambda relation: Q(open=True))
    patch.setattr(module, "closed_space_q", lambda: Q(open=False))
    patch.setattr(push, "closed_space_q", lambda: Q(open=False))
    tried = case.now - push.RETRY_VOID_EVERY

    def passed(pk, at, **more):
        fields = {"voided_at": case.now - 9 * DAY, "last_updated_at": case.now - 10 * DAY, "open": True,
                  "holder": True, "push_attempts": push.MAX_PUSH_ATTEMPTS, "last_push_failed_at": at}
        return row(pk, **{**fields, **more})
    closed = {"open": False, "voided_at": None, "makerspace": NS(archived_at=case.now - 9 * DAY)}
    table(patch, module.WalletPass, *[passed(i, tried + step) for i, step in enumerate(STEPS)],
          *[passed(10 + i, tried + step, **closed) for i, step in enumerate(STEPS)])
    # A wait that is over (at or past the retry age) is due again; a younger failure still waits.
    assert [r.pk for r in invoke(case.now)] == [0, 1, 10, 11], case.name


def sweep_stamp(invoke, case, patch):
    from apps.card_designs.wallet import service as module
    freeze(case, patch)
    patch.setattr(module, "pass_content", lambda kind, card: {})
    patch.setattr(module, "content_digest", lambda content: "d")
    patch.setattr(module, "space_closed", lambda space: False)
    patch.setattr(module, "update_allowed", lambda *a: False)
    mine, other = (row(pk, holder_kind="member_card", member_card=None, content_digest="d", voided_at=None,
                       makerspace=None, last_updated_at=None, last_push_failed_at=None) for pk in (1, 2))
    table(patch, module.WalletPass, mine, other)
    assert invoke(mine) is False
    assert mine.last_updated_at == case.now and other.last_updated_at is None, case.name


def resume_claims(invoke, case, patch):
    from apps.event_reimbursements import accepted_policy, work_items
    from apps.event_reimbursements.award_models import GrantAward
    due = case.now + DAY
    patch.setattr(accepted_policy, "claim_due", lambda award, programme: due)
    patch.setattr(work_items, "schedule_award_locked", nothing)
    ends, duration, tick = case.now + 30 * DAY, timedelta(hours=2), timedelta(microseconds=1)
    latest = ends - tick
    for step in STEPS:
        award = row(1, request=NS(programme="p", event=NS(ends_at=ends)), state="offered", claim=None,
                    accept_by=latest - duration + step, due_revision=1, version=1)
        other = row(2, request=NS(programme="q", event=NS(ends_at=ends)), state="offered", claim=None,
                    accept_by=case.now, due_revision=1, version=1)
        table(patch, GrantAward, award, other)
        assert invoke("p", duration=duration) == [1]
        assert award.accept_by == min(latest + step, latest), (case.name, step, award.accept_by)
        assert award.claim_due_at == due + duration and (other.accept_by, other.version) == (case.now, 1)


def award_discovery(invoke, case, patch):
    from apps.event_reimbursements import reminders as module
    patch.setattr(module, "reminder_offsets", lambda space, event: (-7200, -3600))
    patch.setattr(module, "undiscovered", lambda rows, **kw: rows)
    patch.setattr(module, "award_identity", lambda award: str(award.pk))
    event = lambda space, status="published": NS(event=NS(makerspace=space, status=status))
    award = lambda pk, accept_by, space="own", offered=None: row(
        pk, request=event(space), state="offered", accept_by=accept_by, offered_at=offered or accept_by - DAY)
    table(patch, module.GrantAward, *[award(i, case.now + step) for i, step in enumerate(STEPS)],
          award(9, case.now + DAY, "other"))
    assert [s.subject for s in invoke("own", case.now, 50, None)] == ["2"], case.name
    for step, kept in zip(STEPS, ((-3600,), (-3600,), (-7200, -3600))):
        ends = case.now + DAY
        table(patch, module.GrantAward, award(1, ends, offered=ends - timedelta(seconds=7200) - step))
        (subject,) = invoke("own", case.now, 50, None)
        assert subject.offsets == kept, (case.name, step, subject.offsets)


class _Unscheduled(Rows):
    """``annotate(Exists(schedule))`` for rows that have no schedule yet: every flag is false."""
    def annotate(self, **flags):
        for found in self.rows:
            found.__dict__.update(dict.fromkeys(flags, False))
        return self


def not_yet_discovered(invoke, case, patch):
    offered = case.now
    rows = _Unscheduled(*[row(i, accept_by=offered + timedelta(seconds=3600) + step, offered_at=offered)
                          for i, step in enumerate(STEPS)])
    got = invoke(rows, space=1, award=True, offsets=(-3600,),
                 due_field="accept_by", activation_field="offered_at")
    assert [r.pk for r in got] == [2], (case.name, [r.pk for r in got])
    assert list(invoke(rows, space=1, award=True, offsets=(), due_field="accept_by",
                       activation_field="offered_at")) == []


def retention_cutoff(invoke, case, patch):
    from apps.evidence import receipt_recovery as module, retention_policy, services_retention
    seen = []
    patch.setattr(retention_policy, "effective_retention_days", lambda pk: 30)
    patch.setattr(retention_policy, "eligible_objects", lambda pk, cutoff: seen.append((pk, cutoff)) or [])
    patch.setattr(module, "_stuck", lambda now: Rows())
    patch.setattr(module, "settings", NS(EVIDENCE_OBJECT_EXPIRY_ENABLED=True))
    patch.setattr(module, "retention_makerspaces", lambda spaces: spaces)
    table(patch, module.Makerspace, row(1))
    assert invoke(NS(pk=1), now=case.now, run_id="r", limit=3) == (0, 0)
    assert seen == [(1, case.now - timedelta(days=30))], case.name


def stale_claims(invoke, case, patch):
    from apps.evidence import receipt_recovery as module
    expiring = module.State.Status.EXPIRING
    for ttl, age in ((10, 60), (900, 900)):
        patch.setattr(module, "settings", NS(EVIDENCE_URL_TTL_SECONDS=ttl))
        stale = case.now - timedelta(seconds=age)
        claimed = lambda pk, at, status=expiring: row(pk, claim_token="t", claimed_at=at, status=status)
        table(patch, module.State, *[claimed(i, stale + step) for i, step in enumerate(STEPS)],
              claimed(7, None), claimed(8, stale - DAY, "other"))
        assert [r.pk for r in invoke(case.now)] == [0, 1, 7], (case.name, ttl)


def recovery_run(invoke, case, patch):
    from apps.evidence import receipt_recovery as module
    from apps.operations.cloud_jobs import rotation
    from apps.tenant_migration import gate_runtime
    instants = []
    table(patch, module.DeploymentRecoveryState, row(1, mode=module.DeploymentRecoveryState.Mode.NORMAL))

    class Spaces(Rows):
        def in_bulk(self, ids):
            return {r.pk: r for r in self.rows if r.pk in ids}
    table(patch, module.Makerspace, row(1), row(2), kind=Spaces)
    patch.setattr(module, "_stuck", lambda now: instants.append(now) or NS(values=lambda name: [1, 2]))
    patch.setattr(rotation, "take", lambda rows, name, limit, **_more: [r.pk for r in rows])
    patch.setattr(gate_runtime, "fanout_tenant_write", lambda *a, **k: nullcontext(True))
    patch.setattr(module, "_settle_space", lambda space, **kw: instants.append(kw["now"]) or (1, 1))
    patch.setattr(module, "settings", NS())
    assert invoke(now=case.now) == 2 and instants == [case.now] * 3, (case.name, instants)


def waiting_cards(invoke, case, patch):
    from apps.id_programmes import cards as module
    freeze(case, patch)
    expiry = case.now + 30 * DAY
    asked = []
    patch.setattr(module, "expiry_for", lambda programme, at: asked.append(at) or expiry)
    low = expiry - module.JUST_RENEWED
    instants = (low - EDGE, low, low + EDGE, expiry, expiry + EDGE)
    cards = Rows(*[row(i, status="approved", expires_at=at, updated_at=case.now) for i, at in enumerate(instants)])
    assert [r.pk for r in invoke(NS(cards=cards), "renew")] == [0, 4], case.name
    assert asked == [case.now]


def invite_cap(invoke, case, patch):
    from apps.card_designs import switches
    from apps.id_programmes import invites as module
    from apps.integrations import dispatch_outbox
    from apps.integrations.models import EmailLog
    from apps.makerspaces import servability
    from apps.tenant_migration import gate_runtime
    freeze(case, patch)
    no_db(patch)
    for target, name in ((gate_runtime, "assert_write_allowed"), (module, "enter_pii_fence"),
                         (module, "lock_makerspaces"), (dispatch_outbox, "dispatch_email")):
        patch.setattr(target, name, nothing)
    patch.setattr(module, "_invite_subject", nothing)
    patch.setattr(servability, "is_servable", lambda space, **_more: True)
    patch.setattr(switches, "programmes_on", lambda space: True)
    start, end = case.bounds
    space = case.space()
    programme = row(2, makerspace_id=1, makerspace=space, email_daily_cap=3, organization=None)
    table(patch, module.IdProgramme, programme)
    table(patch, module.IdProgrammeCard, row(3, programme=programme, makerspace_id=1, user__isnull=True, user=None,
                                              invite_digest="", email="a@example.test", status="approved"))
    mail = lambda pk, at, space_id=1: row(pk, makerspace_id=space_id, source_kind=module.SOURCE_KIND, source_id=2,
                                         source_metadata=NS(card_id=None), status="sent", created_at=at)
    table(patch, EmailLog, *[mail(i, at) for i, at in enumerate((start - EDGE, start, end - EDGE, end))],
          mail(9, start, 8))
    assert invoke(1, 2, 3) == "failed", case.name  # two of today's: under the cap of three
    programme.email_daily_cap = 2
    assert invoke(1, 2, 3) == "daily_cap", case.name
    # One mail at a time, so a day window moved at either end changes an answer.
    programme.email_daily_cap = 1
    for at, today in ((start - EDGE, False), (start, True), (end - EDGE, True), (end, False)):
        table(patch, EmailLog, mail(1, at))
        assert invoke(1, 2, 3) == ("daily_cap" if today else "failed"), (case.name, at)


CASES = dict((
    case_of("card_designs.holder_samples", "_queryset", holder_rows),
    case_of("card_designs.image_adapter.provider", "test", adapter_test),
    case_of("card_designs.photo_cleanup", "_ready", cleaned_photo),
    case_of("card_designs.stored_photo", "claim_key", claim),
    case_of("card_designs.views_holder", "_email_refusal", email_refusal),
    case_of("card_designs.views_jobs", "member_card_query", expiring_cards),
    case_of("card_designs.wallet.push", "_record", push_failure),
    case_of("card_designs.wallet.service", "_due_passes", due_passes),
    case_of("card_designs.wallet.service", "_sweep_pass", sweep_stamp),
    case_of("event_reimbursements.programme_workflow", "_resume_award_clock", resume_claims),
    case_of("event_reimbursements.reminders", "discover_awards", award_discovery),
    case_of("event_reimbursements.reminders", "undiscovered", not_yet_discovered),
    case_of("evidence.receipt_recovery", "_settle_space", retention_cutoff),
    case_of("evidence.receipt_recovery", "_stuck", stale_claims),
    case_of("evidence.receipt_recovery", "recover_interrupted_expiries", recovery_run),
    case_of("id_programmes.cards", "_waiting", waiting_cards),
    case_of("id_programmes.invites", "_claim_invite", invite_cap),
))

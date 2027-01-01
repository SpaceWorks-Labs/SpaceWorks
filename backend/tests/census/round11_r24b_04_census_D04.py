"""Round 24B shard 04 (decisions 627, 760, 996): event-reimbursement deadlines on stand-in rows (the real function, patched lookups).

Each deadline is an absolute instant compared with the clock, never a tenant day; the clock sits at ``end - 1us``, ``end`` and ``end + 1us`` around the
New York scenario day's end and the stored deadline IS ``end``:

* ``projections.claim_detail``    an owner may ``edit`` / ``submit`` while ``due > now`` (strict) and the event has ended (``ends_at <= now``, inclusive);
                                  ``appeal`` while ``appeal_due_at > now`` (strict)
* ``notices.eligible``            an award reminder is sent while ``accept_by > now``, a claim reminder while its due instant is ``> now`` (strict)
* ``reminders.resolve`` / ``dispatch``  the reminder resolves while ``now < due`` (strict); at the due instant nothing is sent
* ``deadlines.advance_locked``    an offered award expires at ``now >= accept_by``; an open claim lapses at ``now >= effective_due_at``; a returned claim at
                                  ``now >= info_due_at``; a rejected claim is finalised at ``now >= appeal_due_at``; a claim opens once ``event.ends_at <= now``
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r24b_world_census_D04 import edges, freeze, key

STRICT = (True, False, False)   # live while now < deadline
INCLUSIVE = (False, True, True)  # due once now >= deadline


def claim(end, **given):
    values = dict(pk=1, uuid="u", version=1, state="open", member_id=1, award_id=1, current_revision_id=None, current_decision_id=None,
                  effective_due_at=end, info_due_at=end, due_revision=1, appeal_due_at=None, appeal_used=False, domain_closed_at=None,
                  created_at=end - timedelta(days=9), draft_payload="{}", award=NS(request=NS()),
                  event=NS(makerspace_id=1, ends_at=end - timedelta(days=1), status="published"))
    values.update(given)
    return NS(**values)


def detail(invoke, case, patch):
    from apps.event_reimbursements import attendance, projections
    end, probes = edges(case)
    patch.setattr(attendance, "participating", lambda request: True)
    patch.setattr(projections, "EventPayoutObligation", NS(objects=NS(filter=lambda **kw: NS(first=lambda: None))))
    for at, live in zip(probes, STRICT, strict=True):
        freeze(patch, at)
        actions = invoke(claim(end), owner=True, detail=False)["allowed_actions"]
        assert ("edit" in actions) is live, (case.name, at, "due > now")
        appeal = invoke(claim(end, state="rejected", appeal_due_at=end), owner=True, detail=False)["allowed_actions"]
        assert ("appeal" in appeal) is live, (case.name, at, "appeal_due_at > now")
    for at, ended in zip(probes, INCLUSIVE, strict=True):
        freeze(patch, at)
        late = claim(end + timedelta(days=9), event=NS(makerspace_id=1, ends_at=end, status="published"))
        assert ("edit" in invoke(late, owner=True, detail=False)["allowed_actions"]) is ended, (case.name, at, "ends_at <= now")


def eligible(invoke, case, patch):
    from apps.event_reimbursements import notices
    end, probes = edges(case)
    space = NS(pk=1)
    event = NS(makerspace_id=1, makerspace=space, status="published")
    for kind, row in (("award_reminder", NS(state="offered", accept_by=end, version=1)),
                      ("claim_open", NS(state="open", effective_due_at=end, info_due_at=end, version=1)),
                      ("claim_reminder", NS(state="returned_for_info", effective_due_at=end + timedelta(days=9), info_due_at=end, version=1))):
        patch.setattr(notices, "MODELS", {"x": NS(objects=NS(filter=lambda **kw: NS(first=lambda: row)))})
        patch.setattr(notices, "coordinates", lambda found: ("x", event, 7))
        patch.setattr(notices, "is_servable", lambda found: True)
        patch.setattr(notices, "eligible_owner", lambda found, owner: True)
        patch.setattr(notices, "module_enabled", lambda found, name: True)
        for at, live in zip(probes, STRICT, strict=True):
            freeze(patch, at)
            envelope = NS(context={"subject_kind": "x", "kind": kind}, source_id=1, makerspace_id=1, recipient_id=7, revision="1")
            assert bool(invoke(envelope)) is live, (case.name, kind, at)


def _reminder_world(patch, end, claim_row):
    from apps.event_reimbursements import reminders
    patch.setattr(reminders, "ReimbursementClaim", NS(objects=NS(filter=lambda **kw: NS(first=lambda: claim_row))))
    patch.setattr(reminders, "reminder_offsets", lambda space, name: (3600,))
    patch.setattr("apps.makerspaces.platform.module_enabled", lambda space, name: True)
    patch.setattr("apps.makerspaces.servability.is_servable", lambda space, **_more: True)
    patch.setattr(reminders, "eligible_owner", lambda space, owner: True)
    return reminders


def resolve(invoke, case, patch):
    end, probes = edges(case)
    row = claim(end)
    _reminder_world(patch, end, row)
    schedule = NS(subject=f"claim:{row.pk}:due:{row.due_revision}", due_at=end, offset_seconds=3600)
    for at, live in zip(probes, STRICT, strict=True):
        assert (invoke(NS(), schedule, at, award=False) is not None) is live, (case.name, at)


def dispatch(invoke, case, patch):
    end, probes = edges(case)
    row = claim(end)
    reminders = _reminder_world(patch, end, row)
    sent = []
    patch.setattr(reminders, "enqueue_locked", lambda found, kind, identity="": (sent.append(kind), object())[1])
    schedule = NS(pk=5, subject=f"claim:{row.pk}:due:{row.due_revision}", due_at=end, offset_seconds=3600)
    for at, live in zip(probes, STRICT, strict=True):
        del sent[:]
        freeze(patch, at)
        invoke(NS(), schedule, NS(), at, NS(), award=False)
        assert bool(sent) is live, (case.name, at)


def advance(invoke, case, patch):
    from apps.event_reimbursements import attendance, deadlines
    end, probes = edges(case)
    closed = []
    patch.setattr(deadlines, "close_award_locked", lambda ctx, **kw: (closed.append(kw["reason"]), True)[1])
    patch.setattr(deadlines, "finalize_terminal_locked", lambda ctx, found, **_more: (closed.append("finalised"), True)[1])
    patch.setattr(deadlines, "attendance_required", lambda award, programme: False)
    patch.setattr(attendance, "current_registration", lambda grant: None)
    ctx = NS(event=NS(status="published", ends_at=end - timedelta(days=1)))
    grant = NS(application=NS(state="confirmed"), member_id=1)

    def run(award_state, claim_row, expect, due_label):
        for at, due in zip(probes, INCLUSIVE, strict=True):
            del closed[:]
            freeze(patch, at)
            invoke(ctx, programme=NS(), pool=NS(), award=NS(state=award_state, request=grant, accept_by=end), claim=claim_row)
            assert (expect in closed) is due, (case.name, due_label, at)

    run("offered", None, "award_expired", "accept_by")
    run("accepted", claim(end, state="open"), "claim_deadline", "effective_due_at")
    run("accepted", claim(end, state="returned_for_info", effective_due_at=end + timedelta(days=9)), "claim_deadline", "info_due_at")
    run("accepted", claim(end + timedelta(days=9), state="rejected", appeal_due_at=end), "finalised", "appeal_due_at")


_DEAD, _N, _R, _P = "event_reimbursements.deadlines", "event_reimbursements.notices", "event_reimbursements.reminders", "event_reimbursements.projections"
CASES = {
    key(_P, "claim_detail"): callable_case(key(_P, "claim_detail"), detail),
    key(_N, "eligible"): callable_case(key(_N, "eligible"), eligible),
    key(_R, "resolve"): callable_case(key(_R, "resolve"), resolve),
    key(_R, "dispatch"): callable_case(key(_R, "dispatch"), dispatch),
    key(_DEAD, "advance_locked"): callable_case(key(_DEAD, "advance_locked"), advance),
}
DATABASE_CASES = set()

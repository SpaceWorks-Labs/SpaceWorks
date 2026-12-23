"""backend-B01 suspicion (b): a lapsed waiter is skipped, never an error that undoes the sweep (no database)."""
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from apps.events.hackathons import admission_promotion as promotion
from apps.presence.guard import MemberPresenceRequired, WaiverAcceptanceRequired


@pytest.mark.parametrize("refusal", [MemberPresenceRequired, WaiverAcceptanceRequired])
def test_a_lapsed_membership_or_waiver_skips_that_group(monkeypatch, refusal):
    def release(ctx, decision):
        raise refusal()

    drafts = SimpleNamespace(filter=lambda **kw: SimpleNamespace(exists=lambda: False), create=lambda **kw: object())
    monkeypatch.setattr(promotion, "ApplicationDecision", SimpleNamespace(objects=drafts))
    monkeypatch.setattr(promotion, "occupancy", lambda event, config: {"offer_spots_left": None})
    monkeypatch.setattr(promotion, "release_decision_locked", release)
    monkeypatch.setattr(promotion.transaction, "atomic", nullcontext)
    ctx = SimpleNamespace(event=object(), config=object(), actor=None)
    app = SimpleNamespace(cohort_id=None)
    reason = promotion.offer_group_locked(ctx, app, SimpleNamespace(version=1), 1,
                                          reason_code="automatic_fifo", batch=object())
    assert reason == "no_longer_eligible"

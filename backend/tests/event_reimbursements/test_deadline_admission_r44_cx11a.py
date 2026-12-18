"""The deadline worker admits the actual event and borrower, without leaking custody."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.encryption.events_admission import EventsAdmissionRequired, current_grant, strict_scope
from apps.event_reimbursements import tasks
from .helpers import accepted

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_event_reimbursements]


def test_deadline_worker_admits_the_borrower_through_private_transitions_then_clears(world, monkeypatch):
    award = accepted(world)
    monkeypatch.setattr(timezone, "now", lambda: world.event.ends_at + timedelta(days=1))
    original = tasks.advance_deadlines_locked
    grants = []
    def observed(ctx, **kwargs):
        grant = current_grant()
        assert grant.events == frozenset({world.event.pk})
        assert grant.members == frozenset({world.owner.pk})
        assert {world.owner.pk, world.manager.pk} <= grant.accounts
        grants.append(grant)
        return original(ctx, **kwargs)
    monkeypatch.setattr(tasks, "advance_deadlines_locked", observed)
    with strict_scope(world.event.pk, fresh=True):
        assert tasks.sweep_one(event_id=world.event.pk, award_id=award.pk) is True
        with pytest.raises(EventsAdmissionRequired) as caught:
            current_grant()
        assert (caught.value.status_code, caught.value.code) == (500, "events_admission_required")
    claim = award.claim
    assert (claim.state, claim.event_id, claim.member_id) == ("open", world.event.pk, world.owner.pk)
    assert len(grants) == 1
    monkeypatch.setattr(timezone, "now", lambda: claim.effective_due_at)
    assert tasks.sweep_one(event_id=world.event.pk, award_id=award.pk) is True
    assert tasks.sweep_one(event_id=world.event.pk, award_id=award.pk) is True
    claim.refresh_from_db()
    world.pool.refresh_from_db()
    assert (claim.state, world.pool.reserved_minor) == ("expired", 0)
    assert claim.domain_closed_at is not None
    assert world.pool.entries.filter(kind="release").count() == 1


def test_deadline_worker_refuses_an_award_addressed_through_another_event_before_preparation(world, make_world, monkeypatch):
    award = accepted(world)
    other = make_world()
    monkeypatch.setattr(tasks, "prepared_boundary", lambda *a, **kw: pytest.fail("foreign award prepared keys"))
    from apps.event_reimbursements.request_models import GrantRequest
    with pytest.raises(GrantRequest.DoesNotExist):
        tasks.sweep_one(event_id=other.event.pk, award_id=award.pk)
    award.refresh_from_db()
    assert (award.state, world.pool.entries.filter(kind="release").count()) == ("accepted", 0)


def test_deadline_transition_helper_cannot_be_called_without_admission(world, monkeypatch):
    monkeypatch.setattr(tasks, "prepared_boundary", lambda *a, **kw: pytest.fail("bare helper prepared keys"))
    with pytest.raises(EventsAdmissionRequired) as caught:
        tasks.sweep_admitted(world.event, None, None, (), None, {}, None)
    assert (caught.value.status_code, caught.value.code) == (500, "events_admission_required")

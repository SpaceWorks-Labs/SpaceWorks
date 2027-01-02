"""D15 notice proofs for the card holders: card issued, event card issued, programme card decided.

Each test drives the real writer (auto-issue, the event reconcile, the programme decision) and asserts the persisted
NotificationEnvelope rows: exact recipient set, exact count, and that a replayed or refused transition adds none.
"""
import pytest
from django.test import TestCase

from apps.integrations.models_contract import NotificationEnvelope
from tests.l3_local.helpers import card_space, manager, member
from tests.lock_order_tracker import track_lock_order

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]


def _rows(space, event):
    return NotificationEnvelope.objects.filter(makerspace=space, event=event)


def test_card_issued_reaches_only_the_holder_once_and_a_replay_or_disabled_space_adds_none():
    from apps.makerspaces import member_card_services as services
    from apps.makerspaces.models import MemberCardSettings

    space = card_space("d15-card-issued")
    holder, holder_membership = member(space, "holder")
    late, late_membership = member(space, "late")
    MemberCardSettings.objects.update_or_create(makerspace=space, defaults={"auto_issue": True})
    with TestCase.captureOnCommitCallbacks(execute=True):
        card = services.auto_issue(holder_membership.pk)
    assert card is not None
    rows = _rows(space, "card_issued")
    assert rows.count() == 1
    row = rows.get()
    assert row.recipient_id == holder.pk
    assert row.audience == "requester"
    assert row.source_kind == "card_designs.card_notice"
    assert row.source_id == str(card.pk)
    assert not _rows(space, "event_card_issued").exists()
    with TestCase.captureOnCommitCallbacks(execute=True):
        assert services.auto_issue(holder_membership.pk) is None  # a live card exists: replay is a no-op
    assert _rows(space, "card_issued").count() == 1
    MemberCardSettings.objects.filter(makerspace=space).update(auto_issue=False)
    with TestCase.captureOnCommitCallbacks(execute=True):
        assert services.auto_issue(late_membership.pk) is None  # auto-issue is off: refused
    assert _rows(space, "card_issued").count() == 1
    assert late.pk not in set(_rows(space, "card_issued").values_list("recipient_id", flat=True))


def test_event_card_issued_reaches_exactly_the_confirmed_registrants_once_and_a_replay_adds_none():
    from apps.card_designs import designs, resolution
    from apps.events import id_cards
    from apps.events.models import EventRegistration
    from tests.l3_local.test_event_cards import _event, _registration

    space, event = _event("d15-event-card")
    sm = manager(space)
    first, first_registration = _registration(space, event, "first")
    second, _second_registration = _registration(space, event, "second")
    gone, gone_registration = _registration(space, event, "gone")
    EventRegistration.objects.filter(pk=gone_registration.pk).update(status=EventRegistration.Status.CANCELLED)
    design, _ = resolution.get_or_create(space, "event_card", actor=sm, event=event)
    designs.publish(sm, design)  # its own on-commit publish hook is not run here; the reconcile is the writer
    with TestCase.captureOnCommitCallbacks(execute=True):
        assert id_cards.reconcile_event(event.pk) == (2, 0)
    rows = _rows(space, "event_card_issued")
    assert rows.count() == 2
    assert set(rows.values_list("recipient_id", flat=True)) == {first.pk, second.pk}
    assert gone.pk not in set(rows.values_list("recipient_id", flat=True))
    assert set(rows.values_list("audience", flat=True)) == {"requester"}
    assert set(rows.values_list("source_kind", flat=True)) == {"card_designs.card_notice"}
    assert first_registration.pk
    with TestCase.captureOnCommitCallbacks(execute=True):
        assert id_cards.reconcile_event(event.pk) == (0, 0)  # every confirmed registrant already holds a card
    assert _rows(space, "event_card_issued").count() == 2
    assert not _rows(space, "card_issued").exists()


@pytest.mark.parametrize("archived", [True, False], ids=["archived", "paused"])
def test_event_design_publish_leaves_card_reconcile_due_for_an_unservable_host(archived):
    from django.utils import timezone

    from apps.audit.models import AuditLog
    from apps.card_designs import designs, notifications, resolution
    from apps.events.models import EventIdCard
    from apps.makerspaces.models import Makerspace
    from tests.l3_local.test_event_cards import _event, _registration

    space, event = _event("d15-event-card-unservable")
    actor = manager(space)
    holder, registration = _registration(space, event)
    design, _ = resolution.get_or_create(space, "event_card", actor=actor, event=event)
    designs.publish(actor, design)
    design.refresh_from_db()
    due = design.event_reconcile_due_at
    assert due is not None
    if archived:
        Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    else:
        Makerspace.objects.filter(pk=space.pk).update(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)
    audit_before = AuditLog.objects.filter(makerspace=space).count()

    with TestCase.captureOnCommitCallbacks(execute=True) as callbacks:
        assert notifications.design_published(design.pk) is None
    design.refresh_from_db()
    assert design.event_reconcile_due_at == due
    assert callbacks == []
    assert not EventIdCard.objects.filter(event=event).exists()
    assert not _rows(space, "event_card_issued").exists()
    assert AuditLog.objects.filter(makerspace=space).count() == audit_before

    Makerspace.objects.filter(pk=space.pk).update(archived_at=None, lifecycle_state=Makerspace.LifecycleState.ACTIVE)
    with TestCase.captureOnCommitCallbacks(execute=True):
        with track_lock_order(pii=True, extra_levels={design._meta.db_table: 3}) as traces:
            notifications.design_published(design.pk)
    assert [name for _, name in traces[0]] == [
        "pii_global", f"pii_tenant:{space.pk}", "makerspaces_makerspace", "events_event", design._meta.db_table,
    ]
    design.refresh_from_db()
    assert design.event_reconcile_due_at is None
    card = EventIdCard.objects.get(event=event)
    assert card.registration_id == registration.pk
    assert _rows(space, "event_card_issued").get().recipient_id == holder.pk


def test_programme_card_decided_tells_the_account_holder_once_and_a_replayed_or_account_less_decision_adds_none():
    from apps.id_programmes import cards as programme_cards
    from apps.id_programmes.join import join
    from tests.l3_local.test_id_programmes import _programme

    space, _org, sm, programme = _programme("d15-programme")
    approved_user, _m = member(space, "approved")
    rejected_user, _m2 = member(space, "rejected")
    approved_card = join(approved_user, programme, answers={})
    rejected_card = join(rejected_user, programme, answers={})
    walk_in = programme_cards.add(sm, programme, name="Walk In", email="walkin@example.com")  # no account
    assert approved_card.status == "pending" and walk_in.user_id is None
    with TestCase.captureOnCommitCallbacks(execute=True):
        programme_cards.decide(sm, programme, "approve", [approved_card.pk, walk_in.pk])
    rows = _rows(space, "programme_card_decided")
    assert rows.count() == 1
    row = rows.get()
    assert row.recipient_id == approved_user.pk
    assert row.audience == "requester"
    assert row.source_id == str(approved_card.pk)
    with TestCase.captureOnCommitCallbacks(execute=True):
        assert programme_cards.decide(sm, programme, "approve", [approved_card.pk]) == []  # already approved
    assert _rows(space, "programme_card_decided").count() == 1
    with TestCase.captureOnCommitCallbacks(execute=True):
        programme_cards.decide(sm, programme, "reject", [rejected_card.pk], reason="Not eligible")
    rows = _rows(space, "programme_card_decided")
    assert rows.count() == 2
    assert set(rows.values_list("recipient_id", flat=True)) == {approved_user.pk, rejected_user.pk}
    with TestCase.captureOnCommitCallbacks(execute=True):
        programme_cards.decide(sm, programme, "revoke", [approved_card.pk], reason="Left the course")
    # Decision 2418: the holder is also told, once, that the card was revoked (same notice, no reason given).
    assert _rows(space, "programme_card_decided").count() == 3
    assert _rows(space, "programme_card_decided").filter(recipient=approved_user).count() == 2
    with TestCase.captureOnCommitCallbacks(execute=True):
        programme_cards.decide(sm, programme, "approve", [rejected_card.pk])  # rejected, then approved
    assert _rows(space, "programme_card_decided").filter(recipient=rejected_user).count() == 2

"""Exact digest recipients, durable source identity and audit deduplication (517/520)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.approval_digest import SOURCE, send_for_space, window_start
from apps.events.services_registration import register
from apps.integrations.models_contract import NotificationEnvelope
from tests.events.collab_helpers import make_staff
from tests.events.ticketing_helpers import account, open_event
from tests.l2_local.test_approval_digest import pending_space
from tests.l2_local.helpers import on
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("key", ["events", "events.approval_digest"])
def test_digest_retains_exact_envelopes_off_and_delivers_new_subject_after_restore(key):
    space, staff, event = pending_space()
    on(space, "events.approval_digest")
    now = timezone.now()
    window = window_start(now).isoformat()
    envelopes = NotificationEnvelope.objects.filter(makerspace=space, source_kind=SOURCE).order_by("pk")
    logs = AuditLog.objects.filter(makerspace=space, action="event.approval_digest_sent").order_by("pk")
    assert send_for_space(space, now) == 1
    identity = (staff.pk, SOURCE, str(space.pk), window[:64], "approval_digest", "events", "staff")
    assert list(envelopes.values_list("recipient_id", "source_kind", "source_id", "revision", "event", "feature", "audience")) == [identity]
    assert list(envelopes.values_list("context", flat=True)) == [{"window": window, "event_ids": [event.pk]}]
    assert list(logs.values_list("action", "actor_id", "meta")) == [("event.approval_digest_sent", None,
        {"recipients": 1, "waiting": 1, "window": window})]
    kept, history = list(envelopes.values()), list(logs.values())
    with no_writes():
        assert send_for_space(space, now) == 1  # same-window recipient count, no second send/audit
    assert list(envelopes.values()) == kept
    assert list(logs.values()) == history
    second = make_staff(space, username="second-digest-organizer")
    second_event = open_event(space, registration_requires_approval=True)
    applicant = account("second-digest-applicant")
    pending = register(second_event, member=applicant, actor=applicant)
    assert pending.status == "pending_approval"
    later = now + timedelta(minutes=31)
    field, original = disable(space, key)
    with no_writes():
        assert send_for_space(space, now) == 0
        assert send_for_space(space, later) == 0
    assert list(envelopes.values()) == kept
    assert list(logs.values()) == history
    restore(space, field, original)
    assert send_for_space(space, later) == 2
    next_window = window_start(later).isoformat()
    assert set(envelopes.values_list("recipient_id", "source_kind", "source_id", "revision")) == {
        (staff.pk, SOURCE, str(space.pk), window[:64]),
        (staff.pk, SOURCE, str(space.pk), next_window[:64]),
        (second.pk, SOURCE, str(space.pk), next_window[:64])}
    assert envelopes.count() == 3
    assert list(envelopes.filter(pk=kept[0]["id"]).values()) == kept
    assert list(envelopes.filter(revision=next_window[:64]).values_list("context", flat=True)) == [
        {"window": next_window, "event_ids": [event.pk, second_event.pk]}] * 2
    assert list(logs.values_list("action", "actor_id", "meta")) == [("event.approval_digest_sent", None,
        {"recipients": 1, "waiting": 1, "window": window}), ("event.approval_digest_sent", None,
        {"recipients": 2, "waiting": 2, "window": next_window})]
    kept, history = list(envelopes.values()), list(logs.values())
    with no_writes():
        assert send_for_space(space, later) == 2
    assert list(envelopes.values()) == kept
    assert list(logs.values()) == history

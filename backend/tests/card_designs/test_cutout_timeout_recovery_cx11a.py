"""Timeout retention and bounded recovery fairness for live cutout switches (517/537)."""
from datetime import timedelta

import pytest
from django.apps import apps
from django.utils import timezone

from apps.card_designs import cutouts, tasks
from apps.card_designs.models_cutout import CardPhotoCutout
from tests.events.checkin_helpers import make_event, make_member
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot
from tests.parity_0120.bg_eraser.conftest import set_photo

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership, pytest.mark.area_events]
SWITCHES = [("member_card", "membership"), ("member_card", "cards.photo_cutout"),
            ("event_card", "events"), ("event_card", "events.id_cards"), ("event_card", "cards.photo_cutout")]


def job_for(space, kind, *, state="queued", attempts=0):
    member = make_member(space, username=f"cutout-{space.pk}")
    if kind == "member_card":
        membership = apps.get_model("makerspaces", "MakerspaceMembership").objects.get(
            makerspace=space, user=member)
        card = apps.get_model("makerspaces", "MemberCard").objects.create(makerspace=space,
            membership=membership, card_number=991)
        set_photo(card, f"member-cards/{space.pk}/retained", content_type="image/png")
    else:
        event = make_event(space)
        registration = apps.get_model("events", "EventRegistration").objects.create(event=event, member=member,
            name="Retained subject", email=member.email, phone="1234567890")
        card = apps.get_model("events", "EventIdCard").objects.create(makerspace=space, event=event,
            registration=registration, valid_until=event.ends_at, photo_object_key=f"card-photos/{space.pk}/retained")
    return CardPhotoCutout.objects.create(makerspace=space, requested_by=member, source_key=card.photo_object_key,
        state=state, attempts=attempts, **{kind: card})


@pytest.mark.parametrize("kind,key", SWITCHES)
@pytest.mark.parametrize("attempts", [1, cutouts.MAX_ATTEMPTS])
def test_disabled_timeout_keeps_running_row_and_never_retries_then_restores(kind, key, attempts, monkeypatch):
    from celery.exceptions import SoftTimeLimitExceeded

    space = live_space("cutout-timeout", MODULE_KEYS)
    job = job_for(space, kind, state="running", attempts=attempts)
    retained = CardPhotoCutout.objects.values().get(pk=job.pk)
    history = list(apps.get_model("audit", "AuditLog").objects.order_by("pk").values())
    before = domain_snapshot()
    field, original = disable(space, key)
    retries = []

    def interrupted(_):
        raise SoftTimeLimitExceeded()

    def retry(**kwargs):
        retries.append(kwargs)
        return RuntimeError("retry requested")

    # Exercise the real task's timeout handler as well as a direct late callback.
    monkeypatch.setattr(cutouts, "run", interrupted)
    monkeypatch.setattr(tasks.process_photo_cutout, "retry", retry)
    with no_writes():
        assert cutouts.timed_out(job.pk) is None
        assert tasks.process_photo_cutout.run(job.pk) == job.pk
    assert retries == []
    assert CardPhotoCutout.objects.values().get(pk=job.pk) == retained
    assert list(apps.get_model("audit", "AuditLog").objects.order_by("pk").values()) == history
    assert domain_snapshot() == before
    restore(space, field, original)
    if attempts < cutouts.MAX_ATTEMPTS:
        assert cutouts.timed_out(job.pk) == cutouts.BACKOFF_SECONDS[attempts - 1]
        assert CardPhotoCutout.objects.values().get(pk=job.pk) == {
            **retained, "state": "queued", "error_code": "provider_timeout"}
        assert list(apps.get_model("audit", "AuditLog").objects.order_by("pk").values()) == history
        with pytest.raises(RuntimeError, match="^retry requested$"):
            # Recreate the running attempt without replacing the retained job.
            CardPhotoCutout.objects.filter(pk=job.pk).update(state="running")
            tasks.process_photo_cutout.run(job.pk)
        assert retries == [{"countdown": cutouts.BACKOFF_SECONDS[attempts - 1]}]
    else:
        assert cutouts.timed_out(job.pk) is None
        job.refresh_from_db()
        assert (job.state, job.attempts, job.error_code) == ("failed", attempts, "provider_timeout")
        assert job.finished_at is not None
        assert list(apps.get_model("audit", "AuditLog").objects.filter(
            action="card.photo_cutout_failed").values_list("actor_id", "target_id", "meta")) == [
                (job.requested_by_id, str(job.pk), {"card_id": job.holder_id, "holder_kind": kind,
                    "cutout_id": job.pk, "error_code": "provider_timeout"})]
        with no_writes():
            assert cutouts.timed_out(job.pk) is None
        assert retries == []


@pytest.mark.parametrize("kind,key", SWITCHES)
@pytest.mark.parametrize("state", ["queued", "running"])
def test_recovery_filters_disabled_rows_before_limit_and_restores_original_id(kind, key, state, monkeypatch):
    disabled_space = live_space("cutout-recovery-off", MODULE_KEYS)
    enabled_space = live_space("cutout-recovery-on", MODULE_KEYS)
    disabled = job_for(disabled_space, kind, state=state)
    enabled = job_for(enabled_space, kind, state=state)
    cutoff = timezone.now() - timedelta(seconds=cutouts.STALE_AFTER_SECONDS + 60)
    CardPhotoCutout.objects.filter(pk=disabled.pk).update(updated_at=cutoff - timedelta(minutes=1))
    CardPhotoCutout.objects.filter(pk=enabled.pk).update(updated_at=cutoff)
    retained = list(CardPhotoCutout.objects.order_by("pk").values())
    before = domain_snapshot()
    dispatched = []
    monkeypatch.setattr(tasks, "dispatch_cutout", dispatched.append)
    field, original = disable(disabled_space, key)
    for _ in range(2):
        with no_writes():
            assert cutouts.resume_stuck(limit=1) == 1
    assert dispatched == [enabled.pk, enabled.pk]
    assert list(CardPhotoCutout.objects.order_by("pk").values()) == retained
    assert domain_snapshot() == before
    restore(disabled_space, field, original)
    dispatched.clear()
    with no_writes():
        assert cutouts.resume_stuck(limit=1) == 1
    assert dispatched == [disabled.pk]
    assert list(CardPhotoCutout.objects.order_by("pk").values()) == retained
    assert domain_snapshot() == before

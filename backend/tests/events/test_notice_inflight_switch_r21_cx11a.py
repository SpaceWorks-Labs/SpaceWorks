"""Capability changes retain committed claims without off-state finalization."""
from contextlib import ExitStack, contextmanager
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.events.contributions.runtime import ContributorPorts
from apps.events.mentoring import notifications as mentoring
from apps.makerspaces.guards import SurfaceOff
from tests.events.notice_switch_support_r21_cx11a import (
    assert_delivered, envelopes, notice_world, subject,
)
from tests.events.test_preparation_refusals_r16_cx11a import retained
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


def switch_off(world, key):
    field = "enabled_features" if "." in key else "enabled_modules"
    original = list(getattr(world.space, field))
    setattr(world.space, field, [value for value in original if value != key])
    world.space.save(update_fields=[field])
    return field, original


def restore_and_deliver(world, kind, saved):
    field, original = saved
    setattr(world.space, field, original)
    world.space.save(update_fields=[field])
    row, worker, _, _ = subject(world, kind)
    row.refresh_from_db()
    assert row.claim_uuid is not None and row.claim_until > timezone.now()
    assert (row.delivered_at, row.attempts) == (None, 1)
    # A restored feature still respects the committed lease.
    before = retained(world.space)
    assert worker.deliver_one(row.pk) is False
    assert retained(world.space) == before
    row.claim_until = timezone.now() - timedelta(seconds=1)
    row.save(update_fields=["claim_until"])
    assert worker.deliver_one(row.pk) is True
    assert_delivered(world, kind, 2)


@pytest.mark.parametrize("kind", ["signup", "booking", "help"])
@pytest.mark.parametrize("key_kind", ["capability", "module"])
@pytest.mark.parametrize("outcome", ["success", "empty", "failure"])
def test_notice_switch_after_real_claim_preserves_rows_and_recovers(
        settings, monkeypatch, kind, key_kind, outcome):
    world = notice_world(settings, monkeypatch)
    row, worker, feature, recipient_ids = subject(world, kind)
    key = feature if key_kind == "capability" else "events"
    method = "deliver_help" if kind == "help" else "deliver_contribution"
    original_delivery = getattr(ContributorPorts, method)
    frozen, saved, boundary_calls = [], [], []
    original_boundary = worker.write_boundary

    @contextmanager
    def counted_boundary(*args, **kwargs):
        boundary_calls.append(True)
        with original_boundary(*args, **kwargs):
            yield

    monkeypatch.setattr(worker, "write_boundary", counted_boundary)
    # The real no-recipient Mentor Desk branch is caused by off-shift mentors.
    availability = [role.availability for role in world.roles]
    if outcome == "empty" and kind == "help":
        for role in world.roles:
            role.availability = []
            role.save(update_fields=["availability"])

    with ExitStack() as fence:
        def disable_after_claim():
            row.refresh_from_db()
            assert (row.delivered_at, row.attempts) == (None, 1)
            assert row.claim_uuid is not None and row.claim_until > timezone.now()
            saved.append(switch_off(world, key))
            frozen.append(retained(world.space))
            fence.enter_context(no_writes())

        def deliver(adapter, **kwargs):
            if outcome == "success":
                result = original_delivery(adapter, **kwargs)
                assert sorted(envelopes(row).values_list("recipient_id", flat=True)) == recipient_ids
                disable_after_claim()
                return result
            disable_after_claim()
            if outcome == "failure":
                raise TimeoutError("ordinary delivery failure")
            # Contributor source checks really observe the now-disabled feature.
            result = original_delivery(adapter, **kwargs)
            assert envelopes(row).count() == 0
            return result

        if outcome == "empty" and kind == "help":
            original_recipients = mentoring.recipients
            def no_recipients(request, event):
                result = original_recipients(request, event)
                assert result == ()
                disable_after_claim()
                return result
            monkeypatch.setattr(mentoring, "recipients", no_recipients)
        else:
            monkeypatch.setattr(ContributorPorts, method, deliver)
        with pytest.raises(SurfaceOff) as caught:
            worker.deliver_one(row.pk)
        assert (caught.value.status_code, str(caught.value.detail["code"]),
                str(caught.value.detail["feature" if "." in key else "module"])) == (
                    404, "feature_disabled" if "." in key else "module_disabled", key)
        assert boundary_calls == [True]  # Refuse before any further preparation.
        assert retained(world.space) == frozen[0]
    monkeypatch.setattr(ContributorPorts, method, original_delivery)
    if outcome == "empty" and kind == "help":
        monkeypatch.setattr(mentoring, "recipients", original_recipients)
        # Restore after enabling the source, before attempting the same notice.
        field, original = saved[0]
        setattr(world.space, field, original)
        world.space.save(update_fields=[field])
        for role, windows in zip(world.roles, availability, strict=True):
            role.availability = windows
            role.save(update_fields=["availability"])
    restore_and_deliver(world, kind, saved[0])


@pytest.mark.parametrize("kind", ["signup", "booking", "help"])
@pytest.mark.parametrize("key_kind", ["capability", "module"])
def test_notice_rechecks_switch_under_final_persistence_locks(settings, monkeypatch, kind, key_kind):
    world = notice_world(settings, monkeypatch)
    row, worker, feature, recipient_ids = subject(world, kind)
    key = feature if key_kind == "capability" else "events"
    original = worker.write_boundary
    calls, frozen, saved = [], [], []

    @contextmanager
    def disable_before_final_locks(target, **kwargs):
        calls.append(True)
        if len(calls) == 1:
            with original(target, **kwargs):
                yield
            return
        # Provider and the post-delivery check have both completed.
        assert len(calls) == 2
        assert sorted(envelopes(row).values_list("recipient_id", flat=True)) == recipient_ids
        saved.append(switch_off(world, key))
        frozen.append(retained(world.space))
        with no_writes():
            with original(target, **kwargs):
                try:
                    yield
                finally:
                    assert retained(world.space) == frozen[0]

    monkeypatch.setattr(worker, "write_boundary", disable_before_final_locks)
    with pytest.raises(SurfaceOff) as caught:
        worker.deliver_one(row.pk)
    assert (caught.value.status_code, str(caught.value.detail["code"]),
            str(caught.value.detail["feature" if "." in key else "module"])) == (
                404, "feature_disabled" if "." in key else "module_disabled", key)
    assert calls == [True, True]
    assert retained(world.space) == frozen[0]
    monkeypatch.setattr(worker, "write_boundary", original)
    restore_and_deliver(world, kind, saved[0])


@pytest.mark.parametrize("key", ["events", "events.mentoring"])
def test_mentor_in_try_switch_refusal_never_persists_retry(settings, monkeypatch, key):
    from django.db.models.query import QuerySet
    from apps.events.mentoring.models_queue import EventHelpRequest

    world = notice_world(settings, monkeypatch)
    row = world.rows["help"]
    original_get = QuerySet.get
    frozen, saved = [], []
    with ExitStack() as fence:
        def get(queryset, *args, **kwargs):
            result = original_get(queryset, *args, **kwargs)
            if (queryset.model is EventHelpRequest and kwargs == {"pk": row.request_id}
                    and queryset.query.select_related == {"type": {}} and not saved):
                # The claim committed; the in-try feature check has not run yet.
                saved.append(switch_off(world, key))
                frozen.append(retained(world.space))
                fence.enter_context(no_writes())
            return result
        monkeypatch.setattr(QuerySet, "get", get)
        with pytest.raises(SurfaceOff) as caught:
            mentoring.deliver_one(row.pk)
        assert (caught.value.status_code, str(caught.value.detail["code"]),
                str(caught.value.detail["feature" if "." in key else "module"])) == (
                    404, "feature_disabled" if "." in key else "module_disabled", key)
        assert len(saved) == 1
        assert retained(world.space) == frozen[0]
        assert envelopes(row).count() == 0
    monkeypatch.setattr(QuerySet, "get", original_get)
    restore_and_deliver(world, "help", saved[0])

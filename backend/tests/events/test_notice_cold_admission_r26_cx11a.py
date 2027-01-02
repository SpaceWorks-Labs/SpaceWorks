"""Every worker claim, finalization and escalation admits before cold custody."""
from contextlib import ExitStack, contextmanager
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.makerspaces.guards import SurfaceOff
from tests.events.notice_switch_support_r21_cx11a import notice_world, subject
from tests.events.test_certificate_preparation_boundary_r25_cx11a import encrypted, block_preparation, no_custody
from tests.events.test_notice_inflight_switch_r21_cx11a import switch_off, restore_and_deliver
from tests.events.test_preparation_refusals_r16_cx11a import retained
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@contextmanager
def independent_custody(world, cold):
    """Seed (cold) tenant custody the way an independent non-events process would (decisions 584/591(g)).

    The seeding runs with the events fence off, because ``prepare_tenants`` demands an admission grant inside
    a strict scope; the worker afterwards stays fully fenced for the boundary under test.
    """
    from apps.encryption import events_admission
    custody = ExitStack()
    token = events_admission._strict.set(False)
    try:
        custody.enter_context(encrypted(world, cold))
    finally:
        events_admission._strict.reset(token)
    with custody:
        yield


@pytest.mark.parametrize("kind", ["signup", "booking", "help"])
@pytest.mark.parametrize("phase", ["claim", "finalize"])
@pytest.mark.parametrize("cold", [False, True], ids=["legacy-no-key", "encrypted-cold-cache"])
def test_worker_rechecks_at_entry_before_preparation(settings, monkeypatch, kind, phase, cold):
    world = notice_world(settings, monkeypatch)
    row, worker, feature, _ = subject(world, kind)
    original, entered, frozen, calls, saved = worker.write_boundary, [], [], [], []
    with ExitStack() as scope, monkeypatch.context() as timing:
        @contextmanager
        def switched(target, **kwargs):
            entered.append(True)
            if phase == "finalize" and len(entered) == 1:
                with original(target, **kwargs):
                    yield
                return
            # Earlier claim/provider work has ended. Establish genuinely cold,
            # independently encrypted custody only at the boundary under test.
            scope.enter_context(independent_custody(world, cold))
            saved.append(switch_off(world, feature))
            frozen.append((retained(world.space), list(type(row).objects.filter(pk=row.pk).values())))
            with monkeypatch.context() as blocked:
                calls.append(block_preparation(blocked, world))
                with no_writes(), original(target, **kwargs):
                    yield
        timing.setattr(worker, "write_boundary", switched)
        with pytest.raises(SurfaceOff) as caught:
            worker.deliver_one(row.pk)
        assert (caught.value.status_code, str(caught.value.detail["code"]),
                str(caught.value.detail["feature"])) == (404, "feature_disabled", feature)
        assert len(entered) == (2 if phase == "finalize" else 1)
        assert calls == [[]] and (retained(world.space), list(type(row).objects.filter(pk=row.pk).values())) == frozen[0]
        no_custody(world)
        timing.setattr(worker, "write_boundary", original)
    # End encrypted custody before restoring legacy setup rows. The identical
    # notice remains available, with its committed lease intact on finalization.
    if phase == "finalize":
        restore_and_deliver(world, kind, saved[0])
    else:
        field, values = saved[0]
        setattr(world.space, field, values)
        world.space.save(update_fields=[field])
        assert worker.deliver_one(row.pk) is True
        row.refresh_from_db()
        assert row.delivered_at is not None and row.attempts == 1


@pytest.mark.parametrize("cold", [False, True])
def test_escalation_admits_before_preparation(settings, monkeypatch, cold):
    from apps.events.mentoring import notifications as worker
    world = notice_world(settings, monkeypatch)
    world.request.state = "open"
    world.request.last_opened_at = timezone.now() - timedelta(minutes=20)
    world.request.save(update_fields=["state", "last_opened_at"])
    original, calls, saved, frozen = worker.write_boundary, [], [], []
    with encrypted(world, cold), monkeypatch.context() as timing:
        @contextmanager
        def switched(target, **kwargs):
            saved.append(switch_off(world, "events.mentoring"))
            frozen.append(retained(world.space))
            with monkeypatch.context() as blocked:
                calls.append(block_preparation(blocked, world))
                with no_writes(), original(target, **kwargs):
                    yield
        timing.setattr(worker, "write_boundary", switched)
        with pytest.raises(SurfaceOff) as caught:
            worker.escalate(event_id=world.event.pk)
        assert (caught.value.status_code, str(caught.value.detail["code"])) == (404, "feature_disabled")
        assert calls == [[]] and retained(world.space) == frozen[0]
        no_custody(world)
        timing.setattr(worker, "write_boundary", original)
        field, values = saved[0]
        setattr(world.space, field, values)
        world.space.save(update_fields=[field])
        assert worker.escalate(event_id=world.event.pk) == 1
        from apps.events.mentoring.models_rounds import MentorNotificationIntent
        assert MentorNotificationIntent.objects.filter(request=world.request, kind="attention").count() == 1
        assert worker.escalate(event_id=world.event.pk) == 0

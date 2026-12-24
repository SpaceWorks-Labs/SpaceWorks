"""Stuck photo cut-outs of an archived or paused space never fill the recovery batch (screens-07 r2 F9)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.card_designs import cutouts, tasks
from apps.card_designs.models_cutout import CardPhotoCutout
from tests.closed_space_helpers import CLOSED, assert_open_spaces_only, close, sweep_queries


def test_the_batch_holds_open_spaces_only(monkeypatch):
    assert_open_spaces_only(sweep_queries(monkeypatch, lambda: cutouts.resume_stuck(limit=5)))


@pytest.mark.django_db
@pytest.mark.parametrize("how", CLOSED)
def test_a_closed_space_does_not_hold_back_an_open_ones_cutout(monkeypatch, how):
    from tests.card_designs.test_cutout_timeout_recovery_cx11a import MODULE_KEYS, SWITCHES, job_for, live_space

    kind = SWITCHES[0][0]
    closed_space, open_space = live_space("cutout-closed", MODULE_KEYS), live_space("cutout-open", MODULE_KEYS)
    stuck, waiting = job_for(closed_space, kind, state="queued"), job_for(open_space, kind, state="queued")
    old = timezone.now() - timedelta(seconds=cutouts.STALE_AFTER_SECONDS + 60)
    CardPhotoCutout.objects.filter(pk=stuck.pk).update(updated_at=old - timedelta(days=1))
    CardPhotoCutout.objects.filter(pk=waiting.pk).update(updated_at=old)
    close(closed_space, how)
    dispatched = []
    monkeypatch.setattr(tasks, "dispatch_cutout", dispatched.append)

    assert cutouts.resume_stuck(limit=1) == 1
    assert dispatched == [waiting.pk]

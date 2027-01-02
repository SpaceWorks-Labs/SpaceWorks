"""Event sweeps leave archived and paused spaces out of their bounded batch (screens-07 r2 F9)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.events import pay_window
from apps.events.models import EventRegistration
from apps.events.programme.broadcast_schedule import resume_scheduled_broadcasts
from apps.events.tasks_cloud import resume_certificates_task
from tests.closed_space_helpers import CLOSED, assert_open_spaces_only, close, sweep_queries
from tests.events.collab_helpers import make_member
from tests.events.test_registration_cancel_api import register
from tests.parity_0120.e_b5.helpers import world


@pytest.mark.parametrize("sweep", [
    lambda: pay_window.due(10), resume_scheduled_broadcasts.run, resume_certificates_task.run,
], ids=["pay-window", "broadcasts", "certificates"])
def test_the_batch_holds_open_spaces_only(monkeypatch, sweep):
    assert_open_spaces_only(sweep_queries(monkeypatch, sweep))


@pytest.mark.django_db
@pytest.mark.parametrize("how", CLOSED)
def test_a_closed_space_does_not_hold_back_an_open_ones_pay_window(how):
    rows = []
    for slug, hours in ((f"pw-closed-{how}", 40), (f"pw-open-{how}", 1)):
        space, event, _staff = world(slug, "events.pay_window", capacity=1, amount="15")
        row = register(event, make_member(space, f"{slug}-a"))
        EventRegistration.objects.filter(pk=row.pk).update(pay_by=timezone.now() - timedelta(hours=hours))
        rows.append((space, row))
    close(rows[0][0], how)

    assert pay_window.due(1) == [rows[1][1].pk]

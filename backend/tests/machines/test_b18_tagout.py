"""backend-B18 F9 and F10: tag-out stops live sessions; release keeps the repair window."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.machines import tagout
from apps.machines.models import MachineDowntime, MachineSession
from tests.machines.session_helpers import open_session, session_world

pytestmark = pytest.mark.django_db


def test_tag_out_stops_the_running_session_and_release_keeps_the_repair_window():
    w = session_world("b18-tag", billing=False)
    w.space.enabled_features = sorted(set(w.space.enabled_features or []) | {"safety.tagout"})
    w.space.save(update_fields=["enabled_features"])
    machine = w.machines[0]
    session = open_session(w, minutes_ago=5)
    back = timezone.now() + timedelta(days=3)
    machine.status = "maintenance"
    machine.save(update_fields=["status"])
    MachineDowntime.objects.create(makerspace=w.space, machine=machine, kind="maintenance", started_by=w.staff,
                                   reason="Belt on order", expected_back_at=back)
    tagout.tag_out(machine, w.staff, "Guard cracked")
    assert MachineSession.objects.get(pk=session.pk).ended_at is not None
    tagout.release(machine, w.staff, "Guard replaced")
    open_row = MachineDowntime.objects.get(machine=machine, ended_at__isnull=True)
    assert (open_row.kind, open_row.reason, open_row.expected_back_at) == ("maintenance", "Belt on order", back)

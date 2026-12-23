"""persona-fx-machines F8: the TV and public "Machines now" never call a held or busy machine "Free"."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.machines.models import Machine, MachineDowntime
from apps.presence.public_feed import machines_now
from tests.machines.session_helpers import features, open_session, session_world

pytestmark = pytest.mark.django_db


def public_world(slug, machines=2):
    w = session_world(slug, billing=False)
    extra = [Machine.objects.create(makerspace=w.space, machine_type=w.kind, name=f"Extra {i:02d}")
             for i in range(max(machines - len(w.machines), 0))]
    Machine.objects.filter(makerspace=w.space).update(is_public=True)
    w.machines = list(Machine.objects.filter(makerspace=w.space).order_by("name", "pk"))
    features(w.space, {"safety.tagout"})
    return w, extra


def states(space):
    return {item["name"]: item["status"] for item in machines_now(space)["items"]}


def test_tagged_out_reads_out_of_service_and_a_live_session_reads_in_use():
    w, _ = public_world("fx-now")
    held, used = w.machines[0], w.machines[1]
    MachineDowntime.objects.create(makerspace=w.space, machine=held, kind="tagout", reason="Guard off")
    open_session(w, machine=used, minutes_ago=5)
    assert states(w.space) == {held.name: "out_of_service", used.name: "in_use"}
    assert machines_now(w.space)["free"] == 0


def test_query_count_does_not_grow_with_the_machines():
    small, _ = public_world("fx-now-small", machines=2)
    large, _ = public_world("fx-now-large", machines=20)
    for w in (small, large):
        open_session(w, machine=w.machines[0], minutes_ago=5)
    with CaptureQueriesContext(connection) as two:
        machines_now(small.space)
    with CaptureQueriesContext(connection) as twenty:
        machines_now(large.space)
    assert len(twenty.captured_queries) == len(two.captured_queries)

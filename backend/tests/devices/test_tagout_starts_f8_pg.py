"""PostgreSQL: a start and a tag-out on two connections can never both win (F8)."""
import threading

import pytest
from django.db import connection, connections, transaction

from apps.devices import services_adapter_commands as commands
from apps.devices.models import AdapterCommand, PrinterJob
from apps.devices.services_locks import lock_tenant
from apps.machines import tagout
from apps.machines.tagout import MachineTaggedOut
from tests.devices.test_start_after_stop_2411_pg import _adapter_job, _adapter_start, _printer_job
from tests.parity_0120.adapter_api.adapter_case import adapter_case

pytestmark = pytest.mark.django_db(transaction=True)

ROUTES = [_adapter_start, _adapter_job, _printer_job]


def _case(slug):
    if connection.vendor != "postgresql":
        pytest.skip("needs row locks")
    case = adapter_case(slug, caps=("status", "events", "control", "job.dispatch"))
    space = case["space"]
    space.enabled_features = sorted({*(space.enabled_features or []), "safety.tagout"})
    space.save(update_fields=["enabled_features"])
    return case


def _run_after(holder, waiter):
    """Run ``holder`` in an open transaction, then ``waiter`` on a second connection, which has to wait."""
    held, release, raised = threading.Event(), threading.Event(), []

    def first():
        try:
            with transaction.atomic():
                holder()
                held.set()
                release.wait(timeout=30)
        finally:
            connections.close_all()

    def second():
        try:
            waiter()
        except MachineTaggedOut as error:
            raised.append(str(error.detail["code"]))
        finally:
            connections.close_all()

    one, two = threading.Thread(target=first), threading.Thread(target=second)
    one.start()
    assert held.wait(timeout=30)
    two.start()
    two.join(timeout=1)
    assert two.is_alive()
    release.set()
    for thread in (one, two):
        thread.join(timeout=30)
    return raised


@pytest.mark.parametrize("prepare", ROUTES)
def test_a_start_behind_a_tag_out_is_refused(prepare):
    case = _case("tagout-first")
    start = prepare(case)

    def tag():
        lock_tenant(case["space"].pk)
        tagout.tag_out(case["machine"], case["manager"], "Lens cracked")

    assert _run_after(tag, start) == ["machine_tagged_out"]
    assert not AdapterCommand.objects.filter(binding_id=case["binding_id"]).exists()
    assert not PrinterJob.objects.filter(makerspace=case["space"]).exists()


@pytest.mark.parametrize("prepare", ROUTES)
def test_a_tag_out_behind_a_start_cancels_it(prepare):
    case = _case("start-first")
    start = prepare(case)
    assert _run_after(start, lambda: tagout.tag_out(case["machine"], case["manager"], "Lens cracked")) == []
    assert not AdapterCommand.objects.filter(binding_id=case["binding_id"], status__in=("queued", "leased")).exists()
    assert not PrinterJob.objects.filter(makerspace=case["space"], command__status__in=("queued", "leased")).exists()


def test_tag_out_with_a_fetched_start_queues_a_stop_and_the_answer_says_so():
    case = _case("tagout-fetched")
    start = commands.enqueue(case["manager"], case["binding_id"], "control", "power", {"on": True})
    AdapterCommand.objects.filter(pk=start.pk).update(status="succeeded")
    row = tagout.tag_out(case["machine"], case["manager"], "Lens cracked")
    assert row.adapter_hold == {"stop_queued": True, "may_still_run": True}
    assert AdapterCommand.objects.filter(binding_id=case["binding_id"], status="queued", params={"on": False}).exists()

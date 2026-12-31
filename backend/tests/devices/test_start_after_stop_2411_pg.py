"""PostgreSQL: a stop and a late start on two connections, ordered by the tenant lock (decision 2411)."""
import threading

import pytest
from django.db import connection, connections, transaction
from django.urls import reverse

from apps.devices import services_adapter_commands as commands
from apps.devices import services_adapter_jobs, services_printer_jobs
from apps.devices.models import AdapterCommand, PrinterJob
from apps.devices.services_adapter_core import AdapterError
from apps.devices.services_locks import lock_tenant
from apps.devices.services_printer_bindings import create_binding
from tests.devices.helpers import create_device, enroll
from tests.parity_0120.adapter_api.adapter_case import adapter_case
from tests.test_machine_service_workflow import in_progress

pytestmark = pytest.mark.django_db(transaction=True)


def _adapter_start(case):
    actor, binding = case["manager"], case["binding_id"]
    return lambda: commands.enqueue(actor, binding, "control", "resume", {}, after_stop=None)


def _adapter_job(case):
    row = in_progress(case["space"], actor=case["manager"], target=case["machine"])
    return lambda: services_adapter_jobs.create_job(case["manager"], case["binding_id"], row.pk, after_stop=None)


def _printer_job(case):
    """A printer on the same machine as the adapter that stops it."""
    space, actor, target = case["space"], case["manager"], case["machine"]
    created = create_device(case["client"], space)
    response, _private, _public = enroll(created["enrollment"])
    assert response.status_code == 200, response.data
    binding = create_binding(actor, space.pk, device_id=created["device"]["id"], machine_id=target.pk)
    row = in_progress(space, actor=actor, target=target)
    return lambda: services_printer_jobs.create_job(actor, space.pk, binding_id=binding.pk, service_request_id=row.pk,
                                                    external_job_id="late", after_stop=None)


@pytest.mark.parametrize("prepare", [_adapter_start, _adapter_job, _printer_job])
def test_a_start_waits_for_the_stop_that_holds_the_lock_and_is_then_refused(prepare):
    if connection.vendor != "postgresql":
        pytest.skip("needs row locks")
    case = adapter_case("after-stop-race", caps=("status", "events", "control", "job.dispatch"))
    actor, binding, space = case["manager"], case["binding_id"], case["space"]
    late = prepare(case)
    stopped, release, refusals = threading.Event(), threading.Event(), []

    def stop():
        try:
            with transaction.atomic():
                lock_tenant(space.pk)
                commands.enqueue(actor, binding, "control", "pause", {})
                stopped.set()
                release.wait(timeout=30)
        finally:
            connections.close_all()

    def start():
        try:
            late()
        except AdapterError as error:
            refusals.append(str(error.detail["code"]))
        finally:
            connections.close_all()

    first, second = threading.Thread(target=stop), threading.Thread(target=start)
    first.start()
    assert stopped.wait(timeout=30)
    second.start()
    second.join(timeout=1)
    assert second.is_alive()  # it waits for the lock: the stop is not yet committed
    release.set()
    for thread in (first, second):
        thread.join(timeout=30)
    assert refusals == ["machine_stopped"]
    assert list(AdapterCommand.objects.filter(binding_id=binding).values_list("command", flat=True)) == ["pause"]
    assert not PrinterJob.objects.filter(makerspace=space).exists()


def test_the_real_query_and_the_screen_read_name_the_same_stop():
    case = adapter_case("after-stop-read")
    url = reverse("devices:admin-adapter-binding-command", args=[case["binding_id"]])
    send = lambda command, **body: case["client"].post(  # noqa: E731
        url, {"capability": "control", "command": command, "params": {}, **body}, format="json")
    stop = send("pause")
    assert stop.status_code == 201, stop.data
    assert send("resume", after_stop=None).data["code"] == "machine_stopped"
    detail = case["client"].get(reverse("devices:admin-adapter-detail", args=[case["device"].pk])).data
    assert detail["bindings"][0]["last_stop_id"] == stop.data["id"]
    assert detail["bindings"][0]["last_stop_age_seconds"] < 60 and detail["bindings"][0]["last_stop_before_yours"] is False
    assert send("resume", after_stop=detail["bindings"][0]["last_stop_id"]).status_code == 201

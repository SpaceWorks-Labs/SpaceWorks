"""PostgreSQL: a stop and a late start on two connections, ordered by the tenant lock (decision 2411)."""
import threading

import pytest
from django.db import connection, connections, transaction
from django.urls import reverse

from apps.devices import services_adapter_commands as commands
from apps.devices.models import AdapterCommand
from apps.devices.services_adapter_core import AdapterError
from apps.devices.services_locks import lock_tenant
from tests.parity_0120.adapter_api.adapter_case import adapter_case

pytestmark = pytest.mark.django_db(transaction=True)


def test_a_start_waits_for_the_stop_that_holds_the_lock_and_is_then_refused():
    if connection.vendor != "postgresql":
        pytest.skip("needs row locks")
    case = adapter_case("after-stop-race")
    actor, binding, space = case["manager"], case["binding_id"], case["space"]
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
            commands.enqueue(actor, binding, "control", "resume", {}, after_stop=None)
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
    assert send("resume", after_stop=detail["bindings"][0]["last_stop_id"]).status_code == 201

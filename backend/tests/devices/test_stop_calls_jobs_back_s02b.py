"""After a stop, no job that was waiting starts the machine (screens-02b-r5 F1, F2)."""
import uuid
from types import SimpleNamespace

import pytest
from django.urls import reverse
from rest_framework.exceptions import NotFound

from apps.devices import services_adapter_jobs, services_commands, stop_jobs
from apps.devices.models import AdapterCommand, Device, DeviceCommand, PrinterJob
from apps.devices.services_adapter_core import AdapterError
from tests.devices.adapter_command_store import Bridge, Rows

MACHINE, OTHER = 7, 8
STOPS = [("pause", {}), ("cancel", {}), ("power", {"on": False})]


class Shop:
    """One machine with a bridge, and jobs that are real, unsaved rows."""

    def __init__(self, monkeypatch):
        self.bridge = Bridge(monkeypatch, ["control", "job.dispatch"])
        self.bridge.on_machine(MACHINE)
        self.events, self.jobs, self.commands = [], [], []
        monkeypatch.setattr(DeviceCommand, "save", lambda row, **kwargs: None)
        monkeypatch.setattr(PrinterJob, "save", lambda row, **kwargs: None)
        monkeypatch.setattr(PrinterJob, "objects", Rows(self.jobs))
        monkeypatch.setattr(DeviceCommand, "objects", Rows(self.commands))
        monkeypatch.setattr(stop_jobs, "lock_job_parents", lambda device, jobs: None)
        monkeypatch.setattr(services_commands, "record",
                            lambda space, device, action, **kw: self.events.append((action, kw["job"].pk, kw["outcome"], kw["actor"])))

    def job(self, status, *, machine=MACHINE, kind="adapter_job", device=None):
        device = device or self.bridge.device
        leased = {"lease_token_digest": "d" * 64, "lease_expires_at": self.bridge.now} if status == "leased" else {}
        command = DeviceCommand(makerspace=self.bridge.space, device=device, kind=kind, status=status, device_key_version=1, **leased)
        row = PrinterJob(command=command, makerspace=self.bridge.space, device=device, machine_id=machine, machine_id_snapshot=machine,
                         service_request_id_snapshot=1, created_at=self.bridge._tick(), external_job_id=f"pending-{uuid.uuid4().hex}")
        self.commands.append(command)
        self.jobs.append(row)
        PrinterJob.objects.rows, DeviceCommand.objects.rows = list(self.jobs), list(self.commands)
        return row


def ended(job):
    command = job.command
    return (command.status, command.last_error_code, command.lease_token_digest, job.state) == ("cancelled", "superseded", None, "cancelled")


@pytest.mark.parametrize("stop", STOPS)
def test_a_stop_calls_back_every_waiting_job_of_its_machine_and_no_other(monkeypatch, stop):
    shop = Shop(monkeypatch)
    plug = Device(pk=uuid.uuid4(), makerspace=shop.bridge.space, name="Printer agent", status="active", key_version=1)
    waiting = [shop.job("queued"), shop.job("leased"), shop.job("queued", kind="printer_job", device=plug)]
    confirmed, elsewhere = shop.job("acknowledged"), shop.job("queued", machine=OTHER)
    shop.bridge.send("control", *stop)
    assert all(ended(job) for job in waiting)
    assert (confirmed.command.status, confirmed.state) == ("acknowledged", "awaiting")
    assert (elsewhere.command.status, elsewhere.state) == ("queued", "awaiting")
    assert [(action, pk, outcome, actor.pk) for action, pk, outcome, actor in shop.events] == [
        ("printer_job_cancelled", job.pk, "superseded", 5) for job in waiting]


def test_a_start_calls_nothing_back(monkeypatch):
    shop = Shop(monkeypatch)
    job = shop.job("queued")
    shop.bridge.send("control", "resume")
    shop.bridge.send("control", "power", {"on": True})
    assert job.command.status == "queued"


def test_cancel_job_calls_back_its_own_job_only_and_leaves_commands_alone(monkeypatch):
    shop = Shop(monkeypatch)
    mine, next_one, elsewhere = shop.job("leased"), shop.job("queued"), shop.job("queued", machine=OTHER)
    resume = shop.bridge.send("control", "resume")
    sent = shop.bridge.send("job.dispatch", "cancel_job", {"job_id": str(mine.pk)})
    shop.bridge.send("job.dispatch", "cancel_job", {"job_id": str(elsewhere.pk)})
    assert ended(mine) and sent.status == "queued"  # the bridge hears of it too: it may have started before its ack
    assert {next_one.command.status, elsewhere.command.status, resume.status} == {"queued"}


def test_a_stop_reaches_the_starts_of_every_bridge_of_that_machine(monkeypatch):
    shop = Shop(monkeypatch)
    plug = shop.bridge.bind(["control"])
    shop.bridge.on_machine(MACHINE, plug)
    on = AdapterCommand(pk=uuid.uuid4(), device=shop.bridge.device, binding=plug, capability="control", command="power", params={"on": True})
    shop.bridge.commands.append(on)
    shop.bridge.send("control", "pause")
    assert (on.status, on.result_code) == ("failed", "superseded")


def test_the_automatic_power_off_calls_the_waiting_job_back_too(monkeypatch):
    shop = Shop(monkeypatch)
    job = shop.job("queued")
    shop.bridge.power_off(monkeypatch)
    assert ended(job) and shop.events[0][3] is None


def test_the_ack_of_a_job_a_stop_ended_says_so_and_an_unknown_job_stays_404(monkeypatch):
    shop = Shop(monkeypatch)
    ended_job, running, away = shop.job("leased"), shop.job("acknowledged"), shop.job("leased")
    shop.bridge.send("control", "cancel")
    away.command.last_error_code = "target_unavailable"
    known = {job.pk: job for job in shop.jobs}

    def owned(device, job_id, **kwargs):
        if job_id not in known:
            raise NotFound()
        return known[job_id], known[job_id].command

    monkeypatch.setattr(services_adapter_jobs, "owned_job", owned)
    monkeypatch.setattr(services_adapter_jobs, "live_target", lambda *args, **kwargs: None)
    own = lambda job_id: services_adapter_jobs._own_job(None, job_id, device=shop.bridge.device)  # noqa: E731
    with pytest.raises(AdapterError) as refused:
        own(ended_job.pk)
    assert (refused.value.status_code, refused.value.detail["code"]) == (409, "command_superseded")
    assert own(running.pk)[1] is running and own(away.pk)[1] is away  # the ordinary answers of ack stay for these
    with pytest.raises(NotFound):
        own(uuid.uuid4())


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("stop", ["cancel", "cancel_job"])
def test_the_routes_never_lease_a_job_again_after_a_stop(stop):
    from datetime import timedelta
    from django.utils import timezone
    from tests.parity_0120.adapter_api.test_job_dispatch import dispatched
    case = dispatched(f"stop-job-{stop.replace('_', '-')}")
    leased = case["sim"].post("jobs/lease").data["job"]
    body = {"capability": "control", "command": "cancel", "params": {}} if stop == "cancel" else {
        "capability": "job.dispatch", "command": "cancel_job", "params": {"job_id": leased["job_id"]}}
    sent = case["client"].post(reverse("devices:admin-adapter-binding-command", args=[case["binding_id"]]), body, format="json")
    assert sent.status_code == 201, sent.data
    late = case["sim"].post(f"jobs/{leased['job_id']}/ack", {"lease_token": leased["lease_token"], "external_job_id": "vendor-1"})
    assert (late.status_code, late.data["code"]) == (409, "command_superseded")
    DeviceCommand.objects.filter(status="leased").update(lease_expires_at=timezone.now() - timedelta(seconds=1))
    assert case["sim"].post("jobs/lease").data["job"] is None

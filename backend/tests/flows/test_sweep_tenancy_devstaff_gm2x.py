"""GAP-MACH2B tenancy sweep: device STAFF routes (printer, label, type-integration, shelf), the printer/label signed
credential routes and the member watch routes (decisions 1168/1172). Foreign id and missing id must be one refusal."""
import uuid

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.devices.models import DeviceCommand
from tests.devices import route_world_cx11b_g3 as rw
from tests.devices.helpers_labels import label_case
from tests.devices.printer_helpers import printer_case
from tests.flows.sweep_devices_support_gm2x import (
    adapter_side, client_for, not_concealed, refused_like_missing, signed,
)
from tests.flows.sweep_tenancy_support_gmach import MISSING_UUID, prove_tenancy

pytestmark = pytest.mark.django_db
HOME, FM = "home_makerspace", "foreign_makerspace"
LEASE = "x" * 40


def _tokens(home, foreign, **objects):
    tokens = {HOME: home["space"].pk, FM: foreign["space"].pk}
    for kind, getter in objects.items():
        tokens[f"home:{kind}"], tokens[f"foreign:{kind}"] = getter(home), getter(foreign)
    return tokens


PRINTER = {
    "binding-create": ("devices:admin-printer-binding-list", "POST", {"makerspace_id": FM},
                       lambda h: {"device_id": str(h["device"].pk), "machine_id": h["machine"].pk}),
    "binding-patch": ("devices:admin-printer-binding-detail", "PATCH", {"pk": "foreign:binding"}, lambda h: {"enabled": True}),
    "binding-delete": ("devices:admin-printer-binding-detail", "DELETE", {"pk": "foreign:binding"}, lambda h: None),
    "job-create": ("devices:admin-printer-job-list", "POST", {"makerspace_id": FM},
                   lambda h: {"binding_id": str(h["binding"].pk), "service_request_id": h["request"].pk,
                              "external_job_id": "x-1"}),
    "job-apply": ("devices:admin-printer-job-apply", "POST", {"pk": "foreign:job"}, lambda h: {}),
}


@pytest.mark.parametrize("key", PRINTER)
def test_printer_staff_routes_conceal_a_foreign_space(key):
    home, foreign = printer_case("gm2x-p-home"), printer_case("gm2x-p-foreign")
    tokens = _tokens(home, foreign, binding=lambda c: c["binding"].pk, job=lambda c: c["job"].pk)
    name, method, spec, body = PRINTER[key]
    prove_tenancy(home["client"], name, method, spec, tokens, body(home))


def test_label_staff_route_conceals_a_foreign_batch():
    home, foreign = label_case("gm2x-l-home"), label_case("gm2x-l-foreign")
    tokens = _tokens(home, foreign, batch=lambda c: c["batch"].pk)
    body = {"device_id": str(home["device"].pk), "request_id": str(uuid.uuid4())}
    prove_tenancy(home["client"], "devices:admin-label-command-list", "POST", {"pk": "foreign:batch"}, tokens, body)


ADAPTER_STAFF = {
    "integration-create": ("devices:admin-machine-type-integration-list", "POST",
                           {"makerspace_id": HOME, "type_id": "foreign:mtype"}, {"kind": "printer_agent"}),
    "integration-patch": ("devices:admin-machine-type-integration-detail", "PATCH", {"pk": "foreign:integration"},
                          {"enabled": True}),
    "integration-delete": ("devices:admin-machine-type-integration-detail", "DELETE", {"pk": "foreign:integration"}, None),
    "shelf-coverage": ("devices:admin-shelf-coverage", "POST", {"makerspace_id": FM},
                       {"targets": [{"target_type": "item", "target_id": "1"}]}),
    "shelf-show": ("devices:admin-shelf-show", "POST", {"makerspace_id": FM},
                   {"target_type": "item", "target_id": "1", "mode": "point"}),
    "shelf-clear": ("devices:admin-shelf-clear", "POST", {"makerspace_id": FM}, {}),
    "shelf-checks": ("devices:admin-shelf-checks", "POST", {"makerspace_id": FM},
                     {"entries": [{"location": "A1", "status": "ok"}]}),
}


@pytest.mark.parametrize("key", ADAPTER_STAFF)
def test_integration_and_shelf_staff_routes_conceal_a_foreign_space(key):
    home, foreign = adapter_side("gm2x-st-home"), adapter_side("gm2x-st-foreign")
    tokens = {HOME: home.space.pk, FM: foreign.space.pk}
    for kind in ("mtype", "integration"):
        tokens[f"home:{kind}"], tokens[f"foreign:{kind}"] = home.staff_ids[kind], foreign.staff_ids[kind]
    name, method, spec, body = ADAPTER_STAFF[key]
    if key == "shelf-show":
        from tests.return_helpers import make_product
        body = {**body, "target_id": str(make_product(home.space, "Shelf tool").pk)}
    # shelf-show: no calibrated pointer in this world, so the home control is the same 404 (foreign == missing still proven)
    prove_tenancy(home.client, name, method, spec, tokens, body, control=key != "shelf-show")


def _printer_sides():
    return printer_case("gm2x-pc-home"), printer_case("gm2x-pc-foreign")


def _call(side, name, pk, body):
    return signed(side["device"], side["private"], "POST", reverse(name, args=[pk]), body)


def test_a_foreign_printer_credential_cannot_ack_a_home_command():
    home, foreign = _printer_sides()
    name, body = "devices:device-command-ack", {"lease_token": LEASE}
    refused_like_missing(_call(foreign, name, home["job"].command_id, body), _call(foreign, name, MISSING_UUID, body),
                         (404, "not_found"))
    not_concealed(_call(home, name, home["job"].command_id, body), (404, "not_found"))


def test_a_foreign_printer_credential_cannot_report_telemetry_on_a_home_job():
    home, foreign = _printer_sides()
    name = "devices:device-printer-job-telemetry"
    body = {"external_job_id": home["job"].external_job_id, "telemetry_state": "running", "progress_percent": 5}
    refused_like_missing(_call(foreign, name, home["job"].pk, body), _call(foreign, name, MISSING_UUID, body),
                         (404, "not_found"))
    not_concealed(_call(home, name, home["job"].pk, body), (404, "not_found"))


def test_a_foreign_printer_credential_never_leases_a_home_command():
    """Each tenant queued one printer command; a lease returns the caller's own and leaves the other's queued."""
    home, foreign = _printer_sides()
    target = reverse("devices:device-command-lease")
    mine, theirs = home["job"].command, foreign["job"].command
    leased = signed(foreign["device"], foreign["private"], "POST", target).data["command"]
    assert leased is not None and leased["command_id"] == str(theirs.pk) != str(mine.pk)
    mine.refresh_from_db()
    assert mine.status == DeviceCommand.Status.QUEUED
    assert signed(home["device"], home["private"], "POST", target).data["command"]["command_id"] == str(mine.pk)
    handed = AuditLog.objects.filter(action="devices.command_leased").order_by("pk")
    assert [(row.makerspace_id, row.meta["command_id"]) for row in handed] == [
        (foreign["space"].pk, str(theirs.pk)), (home["space"].pk, str(mine.pk))]


def test_a_foreign_label_credential_cannot_report_a_home_label_result():
    home, foreign = label_case("gm2x-lr-home", sent=True), label_case("gm2x-lr-foreign", sent=True)
    name = "devices:device-label-command-result"
    body = {"operation_id": str(uuid.uuid4()), "outcome": "succeeded", "result_code": "ok"}
    refused_like_missing(_call(foreign, name, home["label"].pk, body), _call(foreign, name, MISSING_UUID, body),
                         (404, "not_found"))
    not_concealed(_call(home, name, home["label"].pk, body), (404, "not_found"))


WATCH = {
    "end": ("devices:member-adapter-watch-end", "DELETE", None, True),
    "signal": ("devices:member-adapter-watch-signal", "POST", {"kind": "offer", "sdp": "v=0"}, True),
    "talk": ("devices:member-adapter-watch-talk", "POST", {"active": True}, False),
}


@pytest.mark.parametrize("key", WATCH)
def test_member_watch_routes_conceal_another_spaces_watch(key):
    home, foreign = adapter_side("gm2x-wt-home"), adapter_side("gm2x-wt-foreign")
    name, method, body, owner = WATCH[key]
    tokens = {f"{p}:watch": rw.watch(w, owner=owner).pk for p, w in (("home", home), ("foreign", foreign))}
    actor = home.member if owner else home.actor
    prove_tenancy(client_for(actor, home.space, False), name, method, {"pk": "foreign:watch"}, tokens, body)

"""GAP-MACH2 states sweep: machine-side STAFF routes against a machine, job, session or batch in each lifecycle state.

Each case builds the home tenant (sweep_tenancy_world_gmach), moves the object into the state, sends the route with a
minimal body and pins the exact (status, code, resulting state) in sweep_states_machines_gmach_expected.json after
review against the decided typed refusals (1124 machine_has_live_work, 1131/1136 machine_retired). Without the json the
run only prints what it saw (discovery).
"""
import json
from datetime import timedelta
from pathlib import Path

import pytest
from django.utils import timezone

from apps.machines.models import Machine, MachineConsumablePool, MachineJobBatch, MachineServiceRequest, MachineSession
from apps.machines.models_consumable_profiles import MachineTypeConsumable
from apps.machines.models_materials import MachineMaterial
from apps.machines.service_workflow_review import CHANGE_CODES
from tests.flows.sweep_tenancy_support_gmach import home_of, pair, resolve, send
from tests.flows.sweep_tenancy_world_gmach import worlds
from tests.flows.test_sweep_tenancy_machines_gmach import CASES as ROUTES

pytestmark = pytest.mark.django_db
# in_progress is not forced: a job in that state without its machine session is not a reachable state
JOB_STATES = [s for s, _ in MachineServiceRequest.Status.choices if s != "in_progress"]
KIND = {"foreign:machine": ("machine", ("active", "retired")), "foreign:job": ("job", tuple(JOB_STATES)),
        "foreign:session": ("session", ("open", "ended")), "foreign:batch": ("batch", ("open", "ended")),
        # GAP-MACH2B: objects with a closed state of their own (is_active) and objects with none (live only)
        "foreign:material": ("material", ("active", "inactive")), "foreign:tconsumable": ("tconsumable", ("active", "inactive")),
        "foreign:mtype": ("mtype", ("active",)), "foreign:pool": ("pool", ("active", "inactive")), "foreign:tdoc": ("tdoc", ("active",)),
        "foreign:document": ("document", ("active",)), "foreign:consumable": ("consumable", ("active",)),
        "foreign:file": ("file", ("active",))}
CASES = []
PICK = {"machine-type-consumable-detail": "foreign:tconsumable"}  # MACH-FINISH: the row, not its machine type, carries the state
for _name, _method, _spec, _body in ROUTES:
    _tokens = [PICK[_name]] if _name in PICK else [t for t in _spec.values() if t in KIND]  # the first object token names the state-bearing object
    if _tokens:
        CASES += [(_name, _method, _spec, _body, KIND[_tokens[0]][0], state) for state in KIND[_tokens[0]][1]]


def _code(choices):
    return choices[0] if isinstance(choices[0], str) else choices[0][0]


BODIES = {  # valid minimal bodies so the state, not validation, decides the outcome
    "admin-machine-job-request-changes": lambda t: {"code": _code(CHANGE_CODES), "message": "m"},
    "admin-machine-job-quote": lambda t: {"estimated_minutes": 10},
    "admin-machine-job-reorder": lambda t: {"position": 1},
    "admin-machine-job-urgent": lambda t: {"urgent": True, "reason": "r"},
    "admin-machine-job-assign": lambda t: {"machine_id": t["home:machine"]},
    "admin-machine-service-request-complete": lambda t: {"actual_minutes": 5},
    "admin-machine-service-request-fail": lambda t: {"reason": "r", "percent_complete": 50, "actual_minutes": 5},
    # GAP-MACH2B valid bodies
    "admin-machine-service-printer-pool-adjustments": lambda t: {"quantity_delta": "-1", "reason": "r"},
    "admin-machine-service-printer-pool-detail": lambda t: {"is_public": True},
    "admin-machine-type-pricing-detail": lambda t: {"rate_per_unit": "1.000", "flat_fee": "0.000", "payment_enabled": False},
    "admin-machine-service-file-presign": lambda t: {"filename": "a.pdf", "content_type": "application/pdf", "size": 10},
    "admin-machine-service-file-finalize": lambda t: {"file_id": t["home:file"]},
    "admin-machine-consumption-log": lambda t: {"quantity": "1"},
    "admin-machine-error-logs": lambda t: {"message": "m", "severity": "info"},
    "admin-machine-usage": lambda t: {"hours": "1", "note": "n"},
    "admin-machine-image": lambda t: {"filename": "a.png", "content_type": "image/png", "size": 100},
    "admin-machine-tagout-release": lambda t: {"note": "n"},
    "admin-machine-type-session-settings": lambda t: {"session_max_minutes": 60},
    "admin-machine-job-batch-complete": lambda t: {"actual_minutes": 5},
    "admin-machine-session-amend": lambda t: {"minutes": 5, "reason": "r"},
    "admin-machine-session-assign": lambda t: {"member_id": t["home:operator_user"], "reason": "r"},
    "machine-material-detail": lambda t: {"name": "Renamed"},
    "machine-type-consumable-detail": lambda t: {"name": "Renamed", "record_by": ["staff"]},
    # MACH-FINISH: bodies that reach the state; a `name|METHOD` key beats the bare route name
    "admin-machine-consumables": lambda t: {"measurement": "count", "label": "Spare filter", "product_id": _new_product(t)},
    "admin-machine-documents": lambda t: {"object_key": "docs/mfin/new.pdf", "doc_type": "manual", "original_filename": "n.pdf",
                                          "content_type": "application/pdf"},
    "admin-machine-image|PUT": lambda t: {"object_key": "machines/mfin/new.png"},
    "admin-machine-job-consumables": lambda t: {"phase": "estimate", "entries": []},
    "machine-type-consumables": lambda t: {"key": "paper2", "name": "Paper", "kind": "material", "unit": "sheet", "record_by": ["staff"]},
    "machine-type-document-presign": lambda t: {"filename": "a.pdf", "content_type": "application/pdf"},
}


def _new_product(tokens):
    from apps.makerspaces.models import Makerspace
    from tests.return_helpers import make_product
    return make_product(Makerspace.objects.get(pk=tokens["home_makerspace"]), "Spare filter").pk


# Decision 1136(a) + 1190(1): every machine writer refuses a retired machine with 409 machine_retired (was seven strict xfails).
RETIRED_WRITERS_ACCEPT = {f"admin-machine-{n}|{m}|retired" for n, m in [
    ("consumable-detail", "DELETE"), ("document-presign", "POST"), ("downtime", "PATCH"), ("image", "DELETE"),
    ("open-access", "PATCH"), ("publicity", "PATCH"), ("tagout", "POST")]}


def _expected():
    path = Path(__file__).with_name("sweep_states_machines_gmach_expected.json")
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


EXPECTED = _expected()


def _put_in(kind, state, pk):
    if kind == "pool" and state == "inactive":
        MachineConsumablePool.objects.filter(pk=pk).update(is_active=False)
    elif kind == "material" and state == "inactive":
        MachineMaterial.objects.filter(pk=pk).update(is_active=False)
    elif kind == "tconsumable" and state == "inactive":
        MachineTypeConsumable.objects.filter(pk=pk).update(is_active=False)
    elif kind == "machine" and state == "retired":
        Machine.objects.filter(pk=pk).update(is_active=False, status="offline")
    elif kind == "job":
        row = MachineServiceRequest.objects.get(pk=pk)
        row.status = state
        row.save(update_fields=["status"])  # queryset.update(status=) is refused: the status is workflow-managed
        if state == "completed":  # a finished job has a date; "not collected" opens 14 days after it
            MachineServiceRequest.objects.filter(pk=pk).update(completed_at=timezone.now() - timedelta(days=15))
    elif kind == "session" and state == "ended":
        MachineSession.objects.filter(pk=pk).update(ended_at=timezone.now(), stop_reason="staff")
    elif kind == "batch" and state == "ended":
        MachineJobBatch.objects.filter(pk=pk).update(ended_at=timezone.now())


def _resulting(kind, pk):
    if kind == "pool":
        return MachineConsumablePool.objects.filter(pk=pk).values_list("is_active", flat=True).first()
    if kind == "material":
        return MachineMaterial.objects.filter(pk=pk).values_list("is_active", flat=True).first()
    if kind == "tconsumable":
        return MachineTypeConsumable.objects.filter(pk=pk).values_list("is_active", flat=True).first()
    if kind in ("mtype", "tdoc", "document", "consumable", "file"):
        return True  # no closed state of their own: only the live outcome is pinned
    if kind == "machine":
        return Machine.objects.get(pk=pk).is_active
    if kind == "job":
        return MachineServiceRequest.objects.get(pk=pk).status
    if kind == "session":
        return MachineSession.objects.get(pk=pk).ended_at is None
    return MachineJobBatch.objects.get(pk=pk).ended_at is None


PARAMS = [pytest.param(c, id=f"{c[0]}-{c[1]}-{c[5]}") for c in CASES]


@pytest.mark.parametrize("case", PARAMS)
def test_route_in_each_lifecycle_state_gives_the_exact_typed_outcome(case):
    name, method, spec, body, kind, state = case
    _home, _foreign, tokens, client = worlds()
    ids = resolve(home_of(spec), tokens)
    pk = tokens[f"home:{kind}"]
    _put_in(kind, state, pk)
    key = f"{name}|{method}|{state}"
    retired_pool = key == "admin-machine-service-printer-pool-adjustments|POST|inactive"
    if retired_pool:
        pool = MachineConsumablePool.objects.get(pk=pk)
        balance = pool.remaining_grams
        adjustment_ids = set(pool.adjustments.values_list("pk", flat=True))
    maker = BODIES.get(f"{name}|{method}") or BODIES.get(name)
    response = send(client, name, method, ids, maker(tokens) if maker else body)
    observed = [response.status_code, pair(response)[1], _resulting(kind, pk)]
    if retired_pool:
        assert observed == [400, "consumable_pool_retired", False]
        pool.refresh_from_db()
        assert pool.remaining_grams == balance
        assert set(pool.adjustments.values_list("pk", flat=True)) == adjustment_ids
        return
    if key in RETIRED_WRITERS_ACCEPT:
        assert observed[:2] == [409, "machine_retired"], (key, observed)
        return
    if EXPECTED is not None and key not in EXPECTED:
        print("SWEEPOBS:" + json.dumps([key, observed]) + " DATA:" + json.dumps(str(getattr(response, "data", ""))[:240]))
        pytest.skip("state not reached (400 validation first), or an artificial state; cell left open")
    if EXPECTED is None:
        print("SWEEPOBS:" + json.dumps([key, observed]))
    else:
        assert observed == EXPECTED[key], (key, observed)

"""GAP-MACH2B states sweep: member-side machine routes against a job, machine, session or supervised session in each state.

The acting client is the HOME job owner (a plain member). Each case moves the home object into the state, sends the route
with a minimal valid body and pins the exact (status, code, resulting state) in sweep_states_member_gm2x_expected.json
after review. Without a pin the run prints what it saw (discovery) and skips; a key that is not pinned leaves its cell open.
"""
import json
from pathlib import Path

import pytest
from django.utils import timezone

from apps.machines.models import Machine, MachineServiceRequest, MachineSession, SupervisedSession, SupervisedUse
from tests.flows.sweep_tenancy_member_support_gm2x import member_worlds
from tests.flows.sweep_tenancy_support_gmach import home_of, pair, resolve, send

pytestmark = pytest.mark.django_db
JOB_STATES = [s for s, _ in MachineServiceRequest.Status.choices if s != "in_progress"]
JOB, MACHINE, SESSION = {"pk": "foreign:job"}, {"machine_id": "foreign:machine"}, {"pk": "foreign:session"}
SUP, USE = {"pk": "foreign:supsession"}, {"pk": "foreign:supuse"}
# (route, METHOD, spec, kind, states, body factory(tokens))
ROUTES = [
    ("member-machine-job-consumables", "POST", JOB, "job", JOB_STATES, lambda t: {"phase": "estimate"}),
    ("member-machine-job-resubmit", "POST", JOB, "job", JOB_STATES, lambda t: {}),
    ("member-machine-service-cancel", "POST", JOB, "job", JOB_STATES, lambda t: {}),
    ("member-machine-session-start", "POST", MACHINE, "machine", ("active", "retired"), lambda t: {}),
    ("member-machine-session-stop", "POST", SESSION, "session", ("open", "ended"), lambda t: {}),
    ("member-supervised-session-open", "POST", MACHINE, "machine", ("active", "retired"), lambda t: {}),
    ("member-supervised-supervisees", "POST", SUP, "supsession", ("open", "closed"), lambda t: {"user_id": t["home:supuser"]}),
    ("member-supervised-supervisee-remove", "DELETE", {**SUP, "user_id": "foreign:supuser"}, "supsession", ("open", "closed"), lambda t: None),
    ("member-supervised-use-start", "POST", SUP, "supsession", ("open", "closed"), lambda t: {"user_id": t["home:supuser"]}),
    ("member-supervised-use-end", "POST", USE, "supuse", ("open", "ended"), lambda t: {}),
    ("member-supervised-session-close", "POST", SUP, "supsession", ("open", "closed"), lambda t: {}),
]
CASES = [(r, state) for r in ROUTES for state in r[4]]
EXPECTED = None
_path = Path(__file__).with_name("sweep_states_member_gm2x_expected.json")
if _path.is_file():
    EXPECTED = json.loads(_path.read_text(encoding="utf-8"))


def _put_in(kind, state, tokens):
    pk = tokens[f"home:{kind}"]
    if kind == "job":
        row = MachineServiceRequest.objects.get(pk=pk)
        row.status = state
        row.save(update_fields=["status"])
    elif kind == "machine" and state == "retired":
        Machine.objects.filter(pk=pk).update(is_active=False, status="offline")
    elif kind == "session" and state == "ended":
        MachineSession.objects.filter(pk=pk).update(ended_at=timezone.now(), stop_reason="staff")
    elif kind == "supsession" and state == "closed":
        SupervisedSession.objects.filter(pk=pk).update(closed_at=timezone.now())
    elif kind == "supuse" and state == "ended":
        SupervisedUse.objects.filter(pk=pk).update(ended_at=timezone.now())


def _resulting(kind, pk):
    if kind == "job":
        return MachineServiceRequest.objects.get(pk=pk).status
    if kind == "machine":
        return Machine.objects.get(pk=pk).is_active
    if kind == "session":
        return MachineSession.objects.get(pk=pk).ended_at is None
    if kind == "supsession":
        return SupervisedSession.objects.get(pk=pk).closed_at is None
    return SupervisedUse.objects.get(pk=pk).ended_at is None


@pytest.mark.parametrize("case", [pytest.param(c, id=f"{c[0][0]}-{c[0][1]}-{c[1]}") for c in CASES])
def test_member_route_in_each_state_gives_the_exact_typed_outcome(case):
    (name, method, spec, kind, _states, body), state = case
    _home, _foreign, tokens, client, _staff = member_worlds()
    _put_in(kind, state, tokens)
    response = send(client, name, method, resolve(home_of(spec), tokens), body(tokens))
    pk = tokens[f"home:{kind}"]
    observed = [response.status_code, pair(response)[1], _resulting(kind, pk)]
    key = f"{name}|{method}|{state}"
    if EXPECTED is None or key not in EXPECTED:
        print("SWEEPOBS:" + json.dumps([key, observed]) + " DATA:" + json.dumps(str(getattr(response, "data", ""))[:240]))
        pytest.skip("GAP-MACH2B discovery: not yet pinned")
    assert observed == EXPECTED[key], (key, observed)

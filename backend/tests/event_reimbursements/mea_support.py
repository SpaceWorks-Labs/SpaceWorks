"""MONEY-EVT-A (decision 1226): HTTP worlds and exact refusal probes for the reimbursement routes.

Builds on ``reimbursement_world`` (real registration, QR attendance, claim, receipt and award rows). Service calls
only prepare state; every cell under test is an HTTP call with an exact (status, code) and a whole-domain snapshot.
"""
import json
from uuid import uuid4

from django.core.cache import cache
from django.urls import resolve, reverse
from django.utils import timezone
from rest_framework.utils.encoders import JSONEncoder

from apps.accounts.models import User
from apps.audit.models import AuditLog
from tests.accounts.test_reauthentication import PASSWORD
from tests.modules.switch_matrix_object_contracts_rest import OPERATIONS
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_reimbursement_support import reimbursement_world
from tests.modules.test_switch_matrix_objects_rest_support import domain_rows

MISSING = 2147483647
OPS = {(op.name, op.method): op for op in OPERATIONS if op.target == "reimbursement"}
SOFT = False  # the probe run prints mismatches instead of failing, so one run reveals every observed value


def build(name, method, make_world, monkeypatch):
    """``reimbursement_world`` plus the world object it keeps to itself: (w, space, client, objects, url, body)."""
    box = {}

    def keep():
        box["w"] = make_world()
        return box["w"]

    space, client, objects, url, body = reimbursement_world(OPS[(name, method)], False, keep, monkeypatch)
    return box["w"], space, client, objects, url, body


def wire(body):
    return json.loads(json.dumps(body, cls=JSONEncoder))


def fresh(body, version, **fields):
    """The same command under a new operation id and the row's current version."""
    return {**body, "operation_id": str(uuid4()), "expected_version": version, **fields}


def fire(client, url, body, method="POST"):
    cache.clear()
    headers = {"HTTP_IDEMPOTENCY_KEY": str(body["operation_id"])} if "operation_id" in body else {}
    return getattr(client, method.lower())(url, body, format="json", **headers)


def actions():
    return list(AuditLog.objects.order_by("pk").values_list("action", flat=True))


def _verdict(response, expected, url):
    got = response_pair(response)
    if SOFT:
        print("MEA-OBSERVE", url, "expected", expected, "got", got, flush=True)
        return
    assert got == expected, (url, got, getattr(response, "data", None))


def refused(client, url, body, expected, *, method="POST"):
    """Exact (status, code), and the refusal wrote nothing: every domain row, child and audit entry is identical."""
    before, audits = domain_rows(), actions()
    response = fire(client, url, body, method)
    _verdict(response, expected, url)
    if not SOFT:
        assert domain_rows() == before and actions() == audits, (url, "a refusal wrote something")
    return response


def accepted(client, url, body, status, *, method="POST"):
    """The home control: the same route, addressed correctly, passes the gate that the probes were refused at."""
    response = fire(client, url, body, method)
    _verdict(response, (status, None), url)
    return response


def same_answer(first, second):
    """Foreign and missing must be indistinguishable: status, code and the exact response bytes."""
    if SOFT:
        print("MEA-OBSERVE same-answer", first.status_code == second.status_code and first.content == second.content,
              flush=True)
        return
    assert (first.status_code, first.content) == (second.status_code, second.content)


def swap(url, name, **kwargs):
    """The route ``name`` with some of ``url``'s own path arguments replaced (pk, claim_id, request_id ...)."""
    return reverse(name, kwargs={**resolve(url).kwargs, **kwargs})


def plain_member(label):
    """A signed-in member account with no staff track anywhere."""
    return User.objects.create_user(username=f"{label}-{uuid4().hex[:8]}", account_kind="member", password=PASSWORD,
        email=f"{label}-{uuid4().hex[:8]}@example.test", email_verified_at=timezone.now())

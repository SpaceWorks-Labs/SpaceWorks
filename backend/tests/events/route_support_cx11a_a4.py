"""A4 HTTP probes: real credentials, retained effects and attempted-write detection."""
from uuid import uuid4

from django.apps import apps
from django.core.cache import cache
from django.urls import reverse

from tests.accounts.superadmin_parity_helpers import bearer
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot


def send(client, name, kwargs, body=None, method="post", *, fresh=False, operation=None):
    cache.clear()
    body = dict(body or {})
    operation = str(uuid4()) if fresh else operation or body.get("operation_id")
    if "operation_id" in body:
        body["operation_id"] = operation
    headers = {"HTTP_IDEMPOTENCY_KEY": operation} if operation else {}
    return getattr(client, method)(reverse(name, kwargs=kwargs), body, format="json", **headers)


def exact(response, status=200, code=None):
    assert response_pair(response) == (status, code), getattr(response, "data", None)
    return getattr(response, "data", None)


def audit(space, action, target, *, count=1):
    rows = apps.get_model("audit", "AuditLog").objects.filter(
        makerspace=space, action=action, target_id=str(target.pk))
    assert rows.count() == count
    return rows.get() if count == 1 else rows


def event_outsider(foreign, native, name, kwargs, body=None, method="post", web_refusal=(403, "permission_denied")):
    # 506/524: real browser event-ID staff surfaces conceal missing and foreign
    # events identically. 494/524: native staff grants keep their tenant binding.
    client = foreign if native else bearer(foreign.handler._force_user)
    with no_domain_writes():
        result = send(client, name, kwargs, body, method)
        absent = send(client, name, {**kwargs, "pk": 2147483647}, body, method)
    refusal = (403, "permission_denied") if native else web_refusal
    exact(result, *refusal)
    exact(absent, *refusal)
    if not native:
        assert result.content == absent.content


def off_restore(space, key, probes, *, off=(404, "not_found"), outsider=None, restored=None):
    """Probes accept fresh=True to test a new UUID as well as a saved receipt.

    Callers make their successful retained writes before entering this helper.
    The raw snapshot includes encrypted rows, immutable snapshots and audits.
    """
    if outsider:
        outsider()
    before = domain_snapshot()
    field, original = disable(space, key)
    for entry in probes:
        probe, refusal = entry if isinstance(entry, tuple) else (entry, off)
        for fresh in (False, True):
            with no_domain_writes():
                result = probe(fresh)
            exact(result, *refusal)
    if outsider:
        outsider()
    assert domain_snapshot() == before
    restore(space, field, original)
    assert domain_snapshot() == before
    if restored:
        # Non-idempotent commands can be exercised on another valid target in
        # a savepoint; their already-retained successful effect remains outside.
        with rolled_back():
            restored()
    if outsider:
        outsider()
    assert domain_snapshot() == before

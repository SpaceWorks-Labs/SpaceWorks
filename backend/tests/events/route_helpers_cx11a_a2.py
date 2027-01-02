"""A2 retained HTTP proofs; real credentials, SQL guard, exact contracts (494/506/520)."""
from uuid import uuid4

from django.apps import apps
from django.core.cache import cache
from django.urls import reverse

from tests.accounts.superadmin_parity_helpers import bearer
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client

P = "events-programme-"


def model(name):
    return apps.get_model("events", name)


def command(version=1, **fields):
    return {"operation_id": str(uuid4()), "expected_version": version, **fields}


def send(client, route, kwargs, body=None, method="post"):
    cache.clear()
    data = body or {}
    headers = {"HTTP_IDEMPOTENCY_KEY": str(data["operation_id"])} if "operation_id" in data else {}
    return getattr(client, method)(reverse(P + route, kwargs=kwargs), data, format="json", **headers)


def staff_world(native):
    space, client, foreign, rows = world(native)
    if not native:
        foreign = bearer(foreign.handler._force_user)
    foreign._a2_browser = not native
    return space, client, foreign, rows


def audits(space, actor, action):
    return apps.get_model("audit", "AuditLog").objects.filter(makerspace=space, actor=actor, action=action)


def cycle(space, client, foreign, route, kwargs, body, inspect, *, switches,
          method="post", status=200, foreign_pair=(403, "permission_denied"),
          outsider_inspect=None, missing_kwargs=None, replay=True, retained_inspect=None,
          alternatives=()):
    """Keep the successful command, then independently disable each prerequisite.

    `inspect` proves the domain effect, not just a response status. Every disabled
    replay AND fresh operation is guarded against attempted SQL, including receipts.
    Member/public collection outsiders can legitimately see their own empty/public
    projection (486); their explicit observer is used instead of invented standing.
    """
    result = send(client, route, kwargs, body, method)
    assert response_pair(result) == (status, None), (route, getattr(result, "data", None))
    inspect(result)
    kept = domain_snapshot()

    def outsider(enabled, refusal):
        if foreign is not None:
            with no_domain_writes():
                denied = send(foreign, route, kwargs, body, method)
            if outsider_inspect:
                outsider_inspect(denied, enabled, refusal)
            else:
                assert response_pair(denied) == foreign_pair, (route, getattr(denied, "data", None))
        if missing_kwargs is not None:
            with no_domain_writes():
                missing = send(foreign or client, route, missing_kwargs, body, method)
            assert response_pair(missing) == foreign_pair
            if foreign is not None and getattr(foreign, "_a2_browser", False) and outsider_inspect is None:
                assert missing.content == denied.content  # 506: byte-identical missing/foreign browser responses.

    for key, refusal in switches:
        other_switches = []
        if key in alternatives:
            for other in alternatives:
                if other != key:
                    other_switches.append(disable(space, other))
            with no_domain_writes():
                isolated = send(client, route, kwargs, body, method)
            assert response_pair(isolated) == (status, None)
            inspect(isolated)
        outsider(True, refusal)
        field, original = disable(space, key)
        attempts = [body]
        if body and "operation_id" in body:
            attempts.append({**body, "operation_id": str(uuid4())})
        for attempt in attempts:
            with no_domain_writes():
                off = send(client, route, kwargs, attempt, method)
            assert response_pair(off) == refusal, (route, key, getattr(off, "data", None))
        outsider(False, refusal)
        assert domain_snapshot() == kept
        if retained_inspect:
            retained_inspect()
        restore(space, field, original)
        if replay or method == "get":
            with no_domain_writes():
                again = send(client, route, kwargs, body, method)
            assert response_pair(again) == (status, None), (route, getattr(again, "data", None))
            inspect(again)
        if retained_inspect:
            retained_inspect()
        outsider(True, refusal)
        assert domain_snapshot() == kept
        for other_field, other_original in reversed(other_switches):
            restore(space, other_field, other_original)
        assert domain_snapshot() == kept
    return result


def judging_switches(key, *features, concealed=False):
    """541: staff event authority is typed; concealed surfaces keep not_found."""
    return tuple((name, (404, "module_disabled" if name == "events" and not concealed else "not_found"))
        for name in dict.fromkeys(("events", key, *features)))


def admission_alternative(space, key):
    if key in ("events.hackathons", "events.applications"):
        disable(space, "events.applications" if key.endswith("hackathons") else "events.hackathons")


def missing_event(kwargs):
    return {**kwargs, "pk": 2147483647}


def participant(rows, native):
    return member_client(rows["membership"].user, native)

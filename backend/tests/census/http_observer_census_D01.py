"""Observe real HTTP creator attempts in existing explicit spy batches.

The response must match the candidate's typed quota exception and every domain row
must be unchanged. Admission additionally requires an exact counted-usage increase;
last-slot means that increase reaches the independently read configured cap exactly.
Unsupported helpers or intentional bookkeeping changes remain gaps.
"""
from contextvars import ContextVar
import inspect
from functools import lru_cache

from tests.census.creator_observations_census_D01 import ATTEMPT, current_test, database_snapshot, emit

HTTP_ATTEMPT = ContextVar("census_http_quota_attempt", default=None)
HTTP_DEPTH = ContextVar("census_http_quota_depth", default=0)


@lru_cache(maxsize=1)
def creator_classes():
    from tests.census.creator_joins_map_census_D01 import load
    from tests.census.creator_sites_census_D01 import transport_of
    return {root.rsplit(".", 1)[0] for row in load()["sites"].values() for root in row["roots"]
            if transport_of(root) == "http"}


def known_creator(view):
    return view is not None and any(
        f"{cls.__module__.removeprefix('apps.')}::{cls.__qualname__}" in creator_classes()
        for cls in type(view).__mro__)


def expected_success(view, method):
    """A single documented success status, never the status the implementation happened to return."""
    from drf_spectacular.drainage import get_override
    if view is None or not method:
        return None
    action = getattr(view, "action_map", {}).get(method.lower(), method.lower())
    handler = getattr(view, action, None)
    annotation = get_override(handler, "schema") or getattr(handler, "kwargs", {}).get("schema")
    for cls in getattr(annotation, "__mro__", ()):
        function = cls.__dict__.get("get_response_serializers")
        if not inspect.isfunction(function):
            continue
        responses = inspect.getclosurevars(function).nonlocals.get("responses")
        if not isinstance(responses, dict):
            continue
        codes = {str(key[0] if isinstance(key, tuple) else key) for key in responses}
        successes = {int(key) for key in codes if key.isdigit() and 200 <= int(key) < 300}
        return successes.pop() if len(successes) == 1 else None
    return None


def pristine_extra_counter(key):
    from apps.managed_hosting import extra_quota_counters
    from apps.managed_hosting.extra_quota_counters_0120 import COUNTERS_0120
    return COUNTERS_0120.get(key) or getattr(extra_quota_counters, key)


def counter_state(space, key):
    from apps.makerspaces import limits
    from apps.makerspaces.limits_usage import _COUNTERS
    from apps.managed_hosting.extra_quotas import COUNTERS
    from apps.managed_hosting.space_quotas import SPACE_QUOTA_KEYS, quota_limit, quota_used
    if space is None or not getattr(space, "pk", None):
        return None
    if key in _COUNTERS:
        return _COUNTERS[key](space), limits.resource_limit(space, key)
    if key in COUNTERS:
        # Read the pristine counter: a test may swap COUNTERS[key] for a spy that must only see product calls.
        return pristine_extra_counter(key)(space), quota_limit(space, key)
    if key in SPACE_QUOTA_KEYS and not key.endswith("amount"):
        return quota_used(space, key), quota_limit(space, key)
    return None


def begin(view=None, method=None):
    HTTP_DEPTH.set(HTTP_DEPTH.get() + 1)
    if current_test() is None or ATTEMPT.get() is not None:
        return
    if not known_creator(view):
        return  # Avoid whole-database snapshots on unrelated reads/login/setup traffic.
    from django.db import connection
    if connection.connection is None:
        return  # An unrelated no-database test is not a creator proof.
    try:
        before = database_snapshot()
    except Exception as exc:
        emit("CJGAP2", {"nodeid": current_test(), "gap": "http_snapshot_unavailable", "exception": type(exc).__name__})
        return
    candidates = []
    try:
        success = expected_success(view, method)
    except Exception as exc:
        success = None
        emit("CJGAP2", {"nodeid": current_test(), "gap": "success_contract_unavailable", "exception": type(exc).__name__})
    token = ATTEMPT.set(candidates)
    HTTP_ATTEMPT.set((token, before, candidates, success))


def candidate_state(frame, key):
    """Read the real key's usage BEFORE the creator writes, never infer it from a test name."""
    space = frame.f_locals.get("makerspace")
    if HTTP_ATTEMPT.get() is None:
        return {}
    try:
        state = counter_state(space, key)
    except Exception:
        return {}
    return {"counter_space": getattr(space, "pk", None), "counter_before": state,
            "adding": frame.f_locals.get("adding", 1)} if state is not None else {}


def end(response=None):
    depth = HTTP_DEPTH.get()
    HTTP_DEPTH.set(max(0, depth - 1))
    if depth > 1:
        return
    attempt = HTTP_ATTEMPT.get()
    if attempt is None:
        return
    token, before, candidates, success = attempt
    HTTP_ATTEMPT.set(None)
    ATTEMPT.reset(token)
    if response is None or not candidates:
        return
    body = getattr(response, "data", None)
    actual = (getattr(response, "status_code", None),
              str(body["code"]) if isinstance(body, dict) and "code" in body else None)
    try:
        after = database_snapshot()
        for candidate in candidates:
            refusal = candidate.get("refusal")
            if refusal is not None:
                if actual != tuple(refusal) or before != after:
                    continue
                publish(candidate, "refused", no_rows=True)
                continue
            if success is None or actual != (success, None):
                continue
            stored = candidate.get("counter_before")
            if stored is None:
                continue
            from apps.makerspaces.models import Makerspace
            space = Makerspace.objects.get(pk=candidate["counter_space"])
            state = counter_state(space, candidate["key"])
            used, cap = stored
            adding = candidate["adding"]
            if state is None or adding <= 0 or state != (used + adding, cap):
                continue
            if cap is not None and used + adding > cap:
                continue
            publish(candidate, "last_slot" if cap is not None and used + adding == cap else "admitted")
    except Exception as exc:
        # Observation failure is a named gap; it never changes the application's result.
        emit("CJGAP2", {"nodeid": current_test(), "gap": "http_proof_unavailable", "exception": type(exc).__name__})


def publish(candidate, phase, *, no_rows=False):
    public = {name: candidate[name] for name in ("site", "key", "root", "transport", "refusal")}
    emit("CJSPY2", {**public, "nodeid": current_test(), "phase": phase,
                    "when": "call", "verified": True, "no_rows": no_rows})
